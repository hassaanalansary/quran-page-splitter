"""The export job: a mushaf's ``lines.zip`` and ``export.zip`` made once, and stored.

::

    owner    POST /mushafs/<id>/exports ─▶ start_line_export_job ──┐
    visitor  POST /gallery/<id>/exports ─▶ start_visitor_export_job┴▶ dispatch ─▶ run_line_export_job

==============  =========================================  ==============================
                The owner                                  A gallery visitor
==============  =========================================  ==============================
Settings        the ones saved on the mushaf               chosen for this export
Pages           the reviewed ones, or every processed one  the reviewed ones
Line images     also stored, at 300 DPI, for the viewer    left as the owner exported them
                and Finalize
Same settings   the copy there is, is replaced             refused: that copy is offered
==============  =========================================  ==============================

An export only reads the mushaf, so it runs beside Ink work and beside other exports.
Detection cancels it (``cancellation.cancel_exports_of_mushaf``).

It is all or nothing. A page that cannot be cut fails the export, and a cancelled one
stores no copy: a copy with pages missing would look finished. So when a container is lost,
the next one starts the export over. And a container that Cloudflare wants back works on:
it has 15 minutes for that, which is longer than most exports take.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from django.db import transaction
from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import (
    ActivityTypeChoices,
    Mushaf,
    Page,
    ProcessJob,
    ProcessJobKindChoices,
    ProcessJobStateChoices,
)
from api.services import activity
from api.services.exports.copies import save_export_copy
from api.services.exports.export_page import store_line_pngs
from api.services.exports.render_page import cut_page_lines, encode_page_lines
from api.services.exports.settings import STORED_LINE_PNG_DPI, ExportSettings, read_export_settings_of_mushaf
from api.services.exports.source_version import compute_source_version
from api.services.exports.write_copy import ExportCopyWriter
from api.services.jobs.admission import refuse_if_queue_is_full
from api.services.jobs.cancellation import is_job_cancellation_requested
from api.services.jobs.creation import create_queued_job
from api.services.jobs.dispatch import choose_long_job_runner, dispatch_job
from api.services.jobs.export_admission import (
    refuse_export_while_detection_runs,
    refuse_if_user_has_too_many_exports,
    refuse_visitor_export,
)
from api.services.jobs.fresh_connection import use_fresh_database_connection
from api.services.jobs.keep_alive import keep_job_alive
from api.services.jobs.progress import record_job_outcome, record_job_progress
from api.services.jobs.queries import is_job_settled, list_active_exports_of_mushaf


def start_line_export_job(
    mushaf: Mushaf,
    *,
    reviewed_only: bool,
    user: User | None = None,
    store_line_images: bool = True,
    job_runner: str | None = None,
) -> ProcessJob:
    """The owner's export, with the settings saved on the mushaf. Returns its job, or the
    one already running for exactly the same export.

    ``store_line_images`` is off for ``make_missing_exports``, which makes copies of what
    is there and changes nothing an owner sees.
    """
    params = describe_export(
        read_export_settings_of_mushaf(mushaf),
        reviewed_only=reviewed_only,
        store_line_images=store_line_images,
        for_visitor=False,
    )
    job_runner = job_runner or choose_long_job_runner()
    with transaction.atomic():
        lock_mushaf_for_new_export(mushaf)
        if running := find_same_export(mushaf, params):
            return running
        refuse_export_while_detection_runs(mushaf.id)
        refuse_if_user_has_too_many_exports(user)
        refuse_if_queue_is_full(job_runner)
        job = create_export_job(mushaf, params, user)
    return dispatch_job(job, job_runner=job_runner)


def start_visitor_export_job(
    mushaf: Mushaf, settings: ExportSettings, *, user: User | None = None, job_runner: str | None = None
) -> ProcessJob:
    """A gallery visitor's export: a copy in settings the mushaf has none in, of its
    reviewed pages. Returns its job, or the one another visitor started for the same."""
    params = describe_export(settings, reviewed_only=True, store_line_images=False, for_visitor=True)
    job_runner = job_runner or choose_long_job_runner()
    with transaction.atomic():
        lock_mushaf_for_new_export(mushaf)
        if running := find_same_export(mushaf, params):
            return running
        refuse_visitor_export(mushaf.id, settings)
        refuse_export_while_detection_runs(mushaf.id)
        refuse_if_queue_is_full(job_runner)
        job = create_export_job(mushaf, params, user)
    return dispatch_job(job, job_runner=job_runner)


def describe_export(
    settings: ExportSettings, *, reviewed_only: bool, store_line_images: bool, for_visitor: bool
) -> dict[str, Any]:
    """The ``params`` of an export's row. Two exports with equal params are the same one."""
    return {
        "line_png_size": str(settings.line_png_size),
        "line_png_dpi": int(settings.line_png_dpi),
        "reviewed_only": reviewed_only,
        "store_line_images": store_line_images,
        "for_visitor": for_visitor,
    }


def lock_mushaf_for_new_export(mushaf: Mushaf) -> None:
    """Hold the mushaf's row until the transaction ends, so that two requests at the same
    moment cannot both find no running export and each start one."""
    Mushaf.objects.select_for_update(no_key=True).filter(pk=mushaf.pk).first()


def find_same_export(mushaf: Mushaf, params: dict[str, Any]) -> ProcessJob | None:
    for job in list_active_exports_of_mushaf(mushaf.id):
        if job.params == params and not job.cancel_requested:
            return job
    return None


def create_export_job(mushaf: Mushaf, params: dict[str, Any], user: User | None) -> ProcessJob:
    page_numbers = list_page_numbers_to_export(mushaf, reviewed_only=params["reviewed_only"])
    if not page_numbers:
        raise HttpError(422, i18n.t("export_nothing_reviewed" if params["reviewed_only"] else "export_nothing"))
    return create_queued_job(
        kind=ProcessJobKindChoices.LINE_EXPORT,
        mushaf=mushaf,
        requested_by=user,
        params=params,
        first_page=page_numbers[0],
        last_page=page_numbers[-1],
        total=len(page_numbers),
    )


def list_page_numbers_to_export(mushaf: Mushaf, *, reviewed_only: bool) -> list[int]:
    pages = Page.objects.filter(mushaf=mushaf).order_by("page_number")
    if reviewed_only:
        pages = pages.filter(reviewed=True)
    return list(pages.values_list("page_number", flat=True))


def run_line_export_job(job: ProcessJob) -> None:
    """Cut every page once, write it into both zips, and store the finished copy."""
    mushaf = job.mushaf
    settings = ExportSettings(job.params["line_png_size"], job.params["line_png_dpi"])
    # Taken before the first page is read: an edit made while the export runs may or may
    # not be in the copy, and the copy must then say it is older than the edits.
    source_version = compute_source_version(mushaf)
    with tempfile.TemporaryDirectory(prefix="satr-export-") as folder:
        writer = ExportCopyWriter(Path(folder), mushaf, settings)
        if not write_pages_of_export(job, writer, settings):
            return
        writer.finish()
        use_fresh_database_connection()
        # The last look before the copy is replaced: detection may have started since.
        if stop_if_cancelled(job):
            return
        record_job_progress(job.id, phase="saving", current_page=None)
        with keep_job_alive(job.id):
            save_export_copy(
                mushaf,
                settings,
                writer,
                folder=str(job.id),
                source_version=source_version,
                requested_by=job.requested_by,
                replace=not job.params["for_visitor"],
            )
    if job.params["store_line_images"]:
        activity.emit(
            mushaf,
            ActivityTypeChoices.LINES_EXPORTED,
            {
                "pages": writer.page_count,
                "line_png_size": settings.line_png_size,
                "line_png_dpi": settings.line_png_dpi,
            },
            actor=job.requested_by,
        )
    record_job_outcome(job.id, ProcessJobStateChoices.COMPLETED, pages_saved=writer.page_count)


def write_pages_of_export(job: ProcessJob, writer: ExportCopyWriter, settings: ExportSettings) -> bool:
    """Every page of the export, one after another. False when the job was stopped on the
    way: cancelled, or given up on (``queries.is_job_settled``)."""
    page_numbers = list_page_numbers_to_export(job.mushaf, reviewed_only=job.params["reviewed_only"])
    record_job_progress(job.id, phase="rendering", total=len(page_numbers), pages_saved=0)
    for page_number in page_numbers:
        use_fresh_database_connection()
        if is_job_settled(job.id) or stop_if_cancelled(job):
            return False
        record_job_progress(job.id, current_page=page_number)
        page = Page.objects.filter(mushaf=job.mushaf, page_number=page_number).first()
        if page is None:
            continue  # deleted while the export ran
        try:
            cut_page = cut_page_lines(job.mushaf, page, settings.line_png_size)
            rendered = encode_page_lines(cut_page, settings.line_png_dpi)
            if job.params["store_line_images"]:
                is_stored_dpi = settings.line_png_dpi == STORED_LINE_PNG_DPI
                store_line_pngs(page, rendered if is_stored_dpi else encode_page_lines(cut_page, STORED_LINE_PNG_DPI))
            writer.add_page(page, rendered)
        except Exception:
            # The error itself settles the job, in execution.execute_job.
            record_job_progress(job.id, stopped_on_page=page_number)
            raise
        record_job_progress(job.id, pages_saved=writer.page_count)
    if not writer.page_count:
        raise RuntimeError("The mushaf has no pages left to export.")
    return True


def stop_if_cancelled(job: ProcessJob) -> bool:
    if not is_job_cancellation_requested(job.id):
        return False
    record_job_outcome(job.id, ProcessJobStateChoices.CANCELLED)
    return True
