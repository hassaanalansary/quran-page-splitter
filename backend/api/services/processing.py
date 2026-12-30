"""Processing: assemble the engine pipeline from stored templates + request
settings, run it, and persist the resulting coordinates as Page/Line/Segment rows.

This is the only place the ORM and the pure ``core`` engine meet.

The run is *steerable*: callers pass ``should_cancel`` to stop it between pages
and ``on_progress`` to watch it advance (see ``api.services.jobs.kinds.detection``,
which binds both to a background job). Two consequences shape the code below:

* Pages are rendered **lazily**, one at a time, from a single open PDF handle —
  so a cancel never pays for work it is about to throw away, and a 600-page run
  never holds 600 rendered pages in memory.
* The ``ProcessingRun`` row is created **up front** (status ``running``) so each
  page can be persisted in its own transaction the moment it lands. A cancelled
  or crashed run therefore keeps everything it got through.
"""

import io
import json
import logging
import tempfile
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

from django.db import transaction
from django.db.models import Count
from ninja.errors import HttpError
from PIL import Image

from api import i18n, validators
from api.models import ActivityTypeChoices, Mushaf, Page, ProcessingRun, RunStatusChoices, Template
from api.services import activity, coordinates
from api.services.page_images.open_images import OpenPageImages, open_page_images
from api.services.run_debug_images import delete_old_debug_images, store_debug_images_of_stop
from api.services.run_logs import (
    CHUNK_BYTES,
    allocate_run_log,
    attach_run_log,
    detach_run_log,
    find_run_log,
    locate_run_log,
    read_log_tail,
)
from api.services.run_position import find_position_of_run
from api.services.stored_run_logs import fetch_log_to_go_on_with, find_stored_log, store_run_log
from core import pdf
from core.imaging import IgnoreRect
from core.page_detection import (
    AyaSeparatorConfig,
    AyaSeparatorProcessor,
    ExportConfig,
    PageOutcome,
    SuraHeaderLocator,
    build_pipeline,
    init_configs,
)

#: ``on_progress(phase, current_page, pages_saved)`` — ``phase`` is one of
#: ``rendering`` / ``detecting`` / ``saving``, ``current_page`` is a LOGICAL page
#: number, ``pages_saved`` counts pages already written to the DB by this run.
ProgressHook = Callable[[str, int | None, int], None]

logger = logging.getLogger(__name__)


def process(
    mushaf: Mushaf,
    *,
    page_range_start: int,
    page_range_end: int,
    start_sura: int,
    start_aya: int,
    bounds: dict,
    padding: int,
    expected_lines: int,
    sura_header_slots: int,
    sura_header_threshold: float,
    max_sura_headers: int,
    match_threshold: float,
    alternate_horizontal_margin: bool,
    prefer_acceleration: bool,
    should_cancel: Callable[[], bool] | None = None,
    on_progress: ProgressHook | None = None,
    on_run_started: Callable[[uuid.UUID, str], None] | None = None,
    run_to_go_on_with: ProcessingRun | None = None,
) -> dict:
    """Render + detect a logical page range, persist rows, and log a run.

    ``run_to_go_on_with`` is a run of this same range whose container was lost on the way.
    Its stored pages are kept, and it goes on from the next one (``run_position``).
    """
    sura_template, aya_template = preflight(mushaf, page_range_start, page_range_end)

    crop_cfg, det_cfg, proc_cfg = init_configs(
        bounds["x"],
        bounds["y"],
        bounds["w"],
        bounds["h"],
        padding,
        alternate_horizontal_margin,
        sura_header_slots,
        sura_header_threshold,
        max_sura_headers,
    )
    export_cfg = ExportConfig(
        export_images=False,
        export_coordinates=True,
        start_sura=start_sura,
        start_aya=start_aya,
        expected_lines=expected_lines,
    )
    sura_header_locator = SuraHeaderLocator(
        load_template_image(sura_template),
        ignore=build_ignore_rect(sura_template.ignore_rects),
        slots=sura_header_slots,
        threshold=sura_header_threshold,
        max_sura_headers=max_sura_headers,
        prefer_acceleration=prefer_acceleration,
    )
    aya_processor = AyaSeparatorProcessor(
        template=load_template_image(aya_template),
        config=AyaSeparatorConfig(match_threshold=match_threshold),
        ignore_rect=build_ignore_rect(aya_template.ignore_rects),
        prefer_acceleration=prefer_acceleration,
    )

    page_numbers = list(range(page_range_start, page_range_end + 1))
    filenames = [f"{n}.png" for n in page_numbers]
    overrides = dict(
        Page.objects.filter(mushaf=mushaf, page_number__in=page_numbers).values_list("page_number", "source_pdf_page")
    )

    delete_old_debug_images()

    settings_used = {
        "padding": padding,
        "expected_lines": expected_lines,
        "sura_header_slots": sura_header_slots,
        "sura_header_threshold": sura_header_threshold,
        "max_sura_headers": max_sura_headers,
        "match_threshold": match_threshold,
        "alternate_horizontal_margin": alternate_horizontal_margin,
        "prefer_acceleration": prefer_acceleration,
        "start_sura": start_sura,
        "start_aya": start_aya,
        "bounds": bounds,
    }

    mark_stale_runs_interrupted(mushaf)
    if run_to_go_on_with is None:
        run = create_run(mushaf, settings_used, page_range_start, page_range_end)
    else:
        run = reopen_run(run_to_go_on_with)
    position = find_position_of_run(run)
    log_path = locate_run_log(run.log_path)
    log_url = f"/api/mushafs/{mushaf.id}/runs/{run.id}/log"
    if on_run_started is not None:
        on_run_started(run.id, log_url)

    saved = position.pages_saved

    def report(phase: str, current_page: int | None) -> None:
        if on_progress is not None:
            on_progress(phase, current_page, saved)

    def persist(outcome: PageOutcome) -> None:
        """Write one finished page immediately, so progress survives a stop."""
        nonlocal saved
        if outcome.coordinates is None:
            return
        page_number = page_range_start + outcome.page_index - 1
        with transaction.atomic():
            coordinates.write_coords_to_page(
                mushaf=mushaf, page_number=page_number, run=run, coord_page=outcome.coordinates
            )
        saved += 1
        report("saving", page_number)

    handler = attach_run_log(log_path, append=run_to_go_on_with is not None)
    try:
        with (
            tempfile.TemporaryDirectory(prefix="satr-detection-") as folder,
            open_page_images(mushaf) as page_images,
        ):
            pipeline = build_pipeline(
                crop_cfg=crop_cfg,
                det_cfg=det_cfg,
                proc_cfg=proc_cfg,
                export_cfg=export_cfg,
                aya_processor=aya_processor,
                results_dir=Path(folder),
                sura_header_locator=sura_header_locator,
            )
            pages_to_do = page_numbers[position.next_page_index - 1 :]
            images = load_pages_one_by_one(page_images, mushaf.first_quran_pdf_page, pages_to_do, overrides, report)
            output = pipeline.run(
                images,
                filenames=filenames,
                should_cancel=should_cancel,
                on_page_start=lambda index, _name: report("detecting", page_range_start + index - 1),
                on_page_done=persist,
                tracker=position.tracker,
                first_page_index=position.next_page_index,
            )
            if isinstance(output.get("abort_at"), dict):
                store_debug_images_of_stop(output["abort_at"], written_under=Path(folder), run_name=log_path.stem)
    except Exception:
        ProcessingRun.objects.filter(id=run.id).update(status=RunStatusChoices.ERROR)
        raise
    finally:
        detach_run_log(handler)
        store_run_log(run.log_path, log_path)

    abort_at = output.get("abort_at")
    cancel_at = output.get("cancel_at")

    #: The logical page the run came to rest on — the one that failed detection,
    #: or the first one a cancel prevented. Both are 1-based within the batch.
    stopped_on: int | None = None
    for detail in (abort_at, cancel_at):
        if isinstance(detail, dict) and detail.get("page_index") is not None:
            stopped_on = page_range_start + detail["page_index"] - 1

    # Detection wrote structure with null sura/aya (see coordinates.write_coords_to_page).
    # One forward walk over the whole mushaf turns that into numbering — the whole
    # mushaf and not just this run's range, because a run that adds or drops an aya
    # shifts every page after it. Runs that saved nothing leave the rows untouched.
    if saved:
        plan = coordinates.renumber_mushaf(mushaf)
        for problem in plan.problems:
            # Not fatal: the walk is still the best numbering available. It means a
            # separator was missed or invented on some page and needs a human.
            logger.warning("renumber %s: %s", mushaf.name, problem)

    with transaction.atomic():
        ProcessingRun.objects.filter(id=run.id).update(
            status=output["status"],
            abort_info=json.dumps(abort_at) if abort_at else "",
        )
        event = {
            "run_id": str(run.id),
            "run_number": ProcessingRun.objects.filter(mushaf=mushaf).count(),
            "status": output["status"],
            "pages_saved": saved,
            "page_range_start": page_range_start,
            "page_range_end": page_range_end,
        }
        if stopped_on is not None:
            event["abort_page"] = stopped_on
        activity.emit(mushaf, ActivityTypeChoices.RUN_FINISHED, event)

    return {
        "run_id": run.id,
        "status": output["status"],
        "pages_processed": output["pages_processed"],
        "pages_saved": saved,
        "stopped_on_page": stopped_on,
        "start_sura": output["start_sura"],
        "start_aya": output["start_aya"],
        "end_sura": output["end_sura"],
        "end_aya": output["end_aya"],
        "results": output["results"],
        "abort_info": abort_at,
        "cancel_info": cancel_at,
        "log_url": log_url,
    }


def create_run(mushaf: Mushaf, settings_used: dict, first_page: int, last_page: int) -> ProcessingRun:
    """The run's row, and the name of its log. Made before the first page, so that each page
    can be stored as a page of this run."""
    return ProcessingRun.objects.create(
        mushaf=mushaf,
        settings=settings_used,
        page_range_start=first_page,
        page_range_end=last_page,
        status=RunStatusChoices.RUNNING,
        log_path=allocate_run_log(),
    )


def reopen_run(run: ProcessingRun) -> ProcessingRun:
    """Go on with a run whose container was lost, and with its log."""
    if run.log_path:
        fetch_log_to_go_on_with(run.log_path, locate_run_log(run.log_path))
    else:  # deleted as an old one in the meantime
        run.log_path = allocate_run_log()
    run.status = RunStatusChoices.RUNNING
    run.save(update_fields=["status", "log_path", "updated_at"])
    return run


def close_run_of_lost_container(run: ProcessingRun, status: str) -> None:
    """What ``process`` does at its end, for a run that no container will finish: number
    the pages it stored, and say how it ended."""
    if run.pages.exists():
        coordinates.renumber_mushaf(run.mushaf)
    ProcessingRun.objects.filter(pk=run.pk).update(status=status)


def preflight(mushaf: Mushaf, page_range_start: int, page_range_end: int) -> tuple[Template, Template]:
    """Everything that must be checked while the caller can still be told.

    Once processing moves to a background job the HTTP response is already sent,
    so a bad range or a missing template would surface as a *failed run* instead
    of a rejected request. Callers therefore run these cheap DB-only checks
    up front (see ``start_detection_job``); ``process`` repeats them so a direct
    call is never left unguarded.
    """
    validators.validate_page_range(mushaf, page_range_start, page_range_end)
    return find_required_templates(mushaf)


def load_pages_one_by_one(
    page_images: OpenPageImages,
    first_quran_pdf_page: int,
    page_numbers: list[int],
    overrides: dict[int, int | None],
    report: Callable[[str, int | None], None],
) -> Iterator[tuple[bytes, str]]:
    """Yield ``(png_bytes, filename)`` one page at a time, when the pipeline asks for it.

    Laziness is what makes a cancel cheap: the pipeline pulls the next page only
    after deciding to process it, so a stop never pays for a page (several MB, and
    ~0.3 s when it has to be drawn) it would discard.
    """
    for n in page_numbers:
        report("rendering", n)
        pdf_index = pdf.logical_to_pdf_index(first_quran_pdf_page, n, overrides.get(n))
        yield page_images.load(pdf_index), f"{n}.png"


def mark_stale_runs_interrupted(mushaf: Mushaf) -> int:
    """Close out ``running`` rows left behind by a crash or a server restart.

    Nothing can finish them — the in-memory job that owned them is gone — so the
    next run on the same mushaf marks them ``interrupted``. Safe to call before
    starting: the job system (``api.services.jobs.admission``) refuses to start a
    second run for a mushaf that already has a live one, so this never touches a run
    still in flight.
    """
    return ProcessingRun.objects.filter(mushaf=mushaf, status=RunStatusChoices.RUNNING).update(
        status=RunStatusChoices.INTERRUPTED
    )


def list_runs(mushaf: Mushaf) -> list[dict]:
    """Processing-run history for a mushaf, newest first.

    ``run_number`` is assigned in chronological order (oldest = #1) so it stays
    stable regardless of display order; ``pages_saved`` is how many pages currently
    point at this run; ``abort_info`` is parsed back from its stored JSON string.
    """
    rows = list(
        mushaf.processing_runs.annotate(pages_saved=Count("pages"))
        .values(
            "id",
            "created_at",
            "status",
            "page_range_start",
            "page_range_end",
            "pages_saved",
            "settings",
            "abort_info",
            "log_path",
        )
        .order_by("created_at")
    )
    serialized = [
        {
            "id": row["id"],
            "run_number": number,
            "created_at": row["created_at"],
            "status": row["status"],
            "page_range_start": row["page_range_start"],
            "page_range_end": row["page_range_end"],
            "pages_saved": row["pages_saved"],
            "settings": row["settings"],
            "abort_info": json.loads(row["abort_info"]) if row["abort_info"] else None,
            "log_url": f"/api/mushafs/{mushaf.id}/runs/{row['id']}/log" if row["log_path"] else None,
        }
        for number, row in enumerate(rows, start=1)
    ]
    return serialized[::-1]


def find_required_templates(mushaf: Mushaf) -> tuple[Template, Template]:
    by_type = {t.type: t for t in mushaf.templates.all()}
    try:
        return by_type["sura_header"], by_type["aya_separator"]
    except KeyError:
        raise HttpError(400, i18n.t("templates_required")) from None


def load_template_image(template: Template) -> Image.Image:
    with template.image.open("rb") as stored:
        image = Image.open(io.BytesIO(stored.read()))
        image.load()
    return image


def build_ignore_rect(data: dict) -> IgnoreRect | None:
    if not data:
        return None
    return IgnoreRect(x=data["x"], y=data["y"], w=data["w"], h=data["h"])


def read_run_log_tail(
    mushaf: Mushaf,
    run_id: uuid.UUID,
    offset: int = 0,
    limit: int = CHUNK_BYTES,
) -> dict:
    """Read a run log forward from ``offset``, for a client that polls as it grows."""
    return read_log_tail(find_log_of_run(mushaf, run_id), offset, limit)


def find_log_of_run(mushaf: Mushaf, run_id: uuid.UUID) -> Path:
    """The run's detailed log on this machine. 404 if the run is not this mushaf's, if its
    log is gone, and while the run's job is still working in a container: the log arrives
    here when it ends (``stored_run_logs``)."""
    run = mushaf.processing_runs.filter(id=run_id).only("log_path").first()
    if run is None or not run.log_path:
        raise HttpError(404, i18n.t("run_no_log"))
    path = find_run_log(run.log_path)
    if path is None and run.jobs.filter(ended_at__isnull=True).exists():
        raise HttpError(404, i18n.t("log_arrives_at_the_end"))
    path = path or find_stored_log(run.log_path)
    if path is None:
        raise HttpError(404, i18n.t("log_not_found"))
    return path
