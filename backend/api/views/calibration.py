"""Calibration endpoints: process a page, correct it, preview, confirm, evaluate.

Page-at-a-time like review, because that is how a person works:
one page processed, reviewed and confirmed before the next is read from it. See
``api.services.calibration`` for the loop and what each step stores.

The page document is large — every blob of every line, about a thousand to a page —
so it goes out through ``JsonResponse`` rather than a response schema, the same
choice ``review-data`` makes: re-validating it would cost more than producing it.
What comes *in* is validated here in full.
"""

import uuid

from django.http import HttpRequest, JsonResponse
from ninja import Router, Schema
from pydantic import Field

from api.auth import current_user
from api.models import ProcessJobKindChoices
from api.services import calibration as calibration_service
from api.services import calibration_batch as batch_service
from api.services import calibration_cuts, fingerprint_updates, library_keys, library_settings
from api.services import calibration_library as library_service
from api.services import calibration_progress as progress_service
from api.services import calibration_saving as saving_service
from api.services import mushaf as mushaf_service
from api.services.jobs.cancellation import request_job_cancellation
from api.services.jobs.kinds.calibration_batch import start_calibration_batch_job
from api.services.jobs.kinds.calibration_page import start_calibration_page_job
from api.services.jobs.kinds.library_rebuild import start_library_rebuild_job
from api.services.jobs.queries import find_latest_job_of_mushaf
from api.services.jobs.serializers import serialize_job
from api.views.processing import JobOut, JobStatusOut

router = Router(tags=["calibration"])

#: Calibration's kinds of job, polled and cancelled from the one screen: a page
#: processed on its own, a batch of pages, and the fingerprint set's rebuild. One runs
#: at a time, as for every kind.
CALIBRATION_JOBS = (
    ProcessJobKindChoices.CALIBRATION,
    ProcessJobKindChoices.CALIBRATION_BATCH,
    ProcessJobKindChoices.LIBRARY_REBUILD,
)


class AllocationIn(Schema):
    """A blob's share of one word: how many of that word's PAWs it carries.

    ``paws`` is 1 for an ordinary body, 0 for a broken fragment of a letter, 2 for
    two bodies printed touching in one word — and always 0 for a mark.
    """

    word_id: int
    paws: int = Field(ge=0, le=calibration_service.MAX_PAWS)


class BlobCutIn(Schema):
    """Where a body two words share divides between them: the lines a person drew
    across it with the knife, page pixels, and each resulting piece's word in piece
    order (rightmost piece first). The server measures the pieces itself."""

    lines: list[list[int]] = Field(min_length=1, max_length=calibration_cuts.MAX_CUT_LINES)
    owners: list[int] = Field(min_length=2, max_length=calibration_service.MAX_PAWS)


class ContentsPartsIn(Schema):
    """What a person decided a blob holds, as the parts of a contents key
    (``core.text.contents``): ``paws`` its letters, piece by piece, and ``marks`` the
    marks touching it — ``null`` inside a list for an open element, ``null`` for the
    whole list when undecided. The server checks every part."""

    paws: list[str | None] | None = None
    marks: list[str | None] | None = None


class BlobEditIn(Schema):
    id: int
    #: What the reviewer decided the blob holds — the role follows from it; null when
    #: nothing is decided. A decided body or mark is a hard constraint from now on.
    decided: ContentsPartsIn | None = None
    #: The reviewer decided these allocations. Omitted means "changed if different".
    ownership_explicit: bool | None = None
    #: "" | broken | uncertain.
    flag: str = ""
    allocations: list[AllocationIn] = Field(default_factory=list)
    #: Not ink of the text — noise the line's cutting left. Text blobs only; read
    #: around, taught nothing, and cut out of the exported line image.
    erased: bool = False
    #: A shared body's knife cut. Omitted or null: none, so its words divide it at
    #: its middle.
    cut: BlobCutIn | None = None


class LineEditIn(Schema):
    snapshot_id: str
    blobs: list[BlobEditIn]


class DraftIn(Schema):
    """The page's editable lines, whole, as the editor holds them now.

    ``revision`` is the draft revision the edits were made on; an older one is
    refused rather than allowed to overwrite newer work. ``request_id`` makes a retry
    of this exact request land once.
    """

    revision: int = Field(ge=0)
    request_id: uuid.UUID
    lines: list[LineEditIn]
    #: Re-read the page under these edits before storing it — how a preview is
    #: accepted, so the stored draft is the previewed one, verdicts and flags too.
    realign: bool = False


class ConfirmIn(DraftIn):
    #: The reviewer has seen what still disagrees with the text and confirms anyway.
    acknowledge_exceptions: bool = False


class KeepIn(Schema):
    #: The changes the reviewer was shown (``changes.signature`` of the page's document).
    signature: str = Field(max_length=64)


class ProcessOut(Schema):
    job: JobOut


class SettingsIn(Schema):
    revision: int = Field(ge=0)
    #: The library's comparison; omitted keeps the current one.
    comparison: str | None = None
    #: The library's LIMIT; null is the comparison's default.
    limit: float | None = None


@router.put("/{mushaf_id}/calibration/settings")
def save_calibration_settings(request: HttpRequest, mushaf_id: uuid.UUID, data: SettingsIn) -> JsonResponse:
    """Save the library's settings. A new LIMIT or comparison regroups the set in the
    background, and is refused while another job holds the mushaf."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    return _json(library_settings.apply_library_settings(mushaf, data.model_dump(), user=current_user(request)))


@router.post("/{mushaf_id}/calibration/library/rebuild", response={202: ProcessOut})
def start_library_rebuild(request: HttpRequest, mushaf_id: uuid.UUID) -> tuple[int, dict]:
    """Regroup the fingerprint set from every confirmed page; returns at once with the
    job to poll. The set answers as it was until the rebuild commits."""
    user = current_user(request)
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user)
    job = start_library_rebuild_job(mushaf, user=user)
    return 202, {"job": serialize_job(job)}


def _json(payload: dict, status: int = 200) -> JsonResponse:
    return JsonResponse(payload, status=status, json_dumps_params={"ensure_ascii": False})


@router.get("/{mushaf_id}/calibration/pages")
def calibration_pages(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    """Which pages have a calibration review, processed or confirmed — for the rail."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return {"pages": calibration_service.page_states(mushaf)}


@router.get("/{mushaf_id}/calibration/job", response=JobStatusOut)
def calibration_job(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    """The mushaf's current or latest calibration processing — one page or a batch.
    The polling endpoint; ``kind`` says which."""
    mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    job = find_latest_job_of_mushaf(mushaf_id, kind=CALIBRATION_JOBS)
    return {"job": serialize_job(job) if job else None}


@router.post("/{mushaf_id}/calibration/cancel", response=JobOut)
def cancel_calibration(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    """Stop the page or the batch being processed. A batch stops between pages, and
    every page it finished stays processed."""
    mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    job = request_job_cancellation(mushaf_id, kind=CALIBRATION_JOBS, message="calibration_no_active_job")
    return serialize_job(job)


class BatchIn(Schema):
    """A range of pages to process for calibration review, one after another."""

    first: int = Field(ge=1)
    last: int = Field(ge=1)
    #: Also process again the drafts nobody has touched, so they read with the
    #: learning as it is now. Drafts somebody worked on are never processed over.
    refresh: bool = False
    #: Say what the batch would do, page by page, and start nothing.
    dry_run: bool = False


@router.post("/{mushaf_id}/calibration/batch", response={200: dict, 202: ProcessOut})
def calibration_batch(request: HttpRequest, mushaf_id: uuid.UUID, data: BatchIn) -> tuple[int, dict]:
    """Process pages ``first``..``last`` for review as one background job.

    With ``dry_run``, the plan instead: each page's fate and why — see
    ``api.services.calibration_batch`` — and what a page has taken to process here.
    """
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    if data.dry_run:
        return 200, batch_service.plan(mushaf, data.first, data.last, refresh=data.refresh)
    job = start_calibration_batch_job(mushaf, data.first, data.last, refresh=data.refresh, user=current_user(request))
    return 202, {"job": serialize_job(job)}


@router.get("/{mushaf_id}/calibration/readiness")
def calibration_readiness(request: HttpRequest, mushaf_id: uuid.UUID) -> JsonResponse:
    """The readiness meter: whether calibration has learned enough that processing the
    rest in bulk loses little. An estimate from the confirmed pages, never a verdict."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(progress_service.readiness(mushaf))


@router.get("/{mushaf_id}/calibration/evaluation")
def calibration_evaluation(request: HttpRequest, mushaf_id: uuid.UUID) -> JsonResponse:
    """Frozen, full-line and calibrated results against every confirmed page.

    Read-only, and switches nothing on: automatic locks stay off until a person has
    read this and approved it.
    """
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(calibration_service.evaluation(mushaf))


@router.get("/{mushaf_id}/pages/{page_number}/calibration/evaluation")
def calibration_evaluation_page(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> JsonResponse:
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(calibration_service.evaluation_page(mushaf, page_number))


@router.get("/{mushaf_id}/pages/{page_number}/calibration")
def page_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> JsonResponse:
    """The page's calibration draft — empty if the page has never been processed."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(calibration_service.page_document(mushaf, page_number))


@router.post("/{mushaf_id}/pages/{page_number}/calibration/process", response={202: ProcessOut})
def process_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> tuple[int, dict]:
    """Process one page for review; returns at once with the job to poll."""
    user = current_user(request)
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user)
    job = start_calibration_page_job(mushaf, page_number, user=user)
    return 202, {"job": serialize_job(job)}


@router.put("/{mushaf_id}/pages/{page_number}/calibration")
def save_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: DraftIn) -> JsonResponse:
    """Save the draft. Never a source of examples — only a confirmation is."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    return _json(
        saving_service.save_page_draft(mushaf, page_number, data.model_dump(mode="json"), user=current_user(request))
    )


@router.post("/{mushaf_id}/pages/{page_number}/calibration/preview")
def preview_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: DraftIn) -> JsonResponse:
    """These edits re-aligned, for the reviewer to accept or discard. Stores nothing."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(calibration_service.preview(mushaf, page_number, data.model_dump(mode="json")))


@router.post("/{mushaf_id}/pages/{page_number}/calibration/confirm")
def confirm_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: ConfirmIn) -> JsonResponse:
    """Approve the whole page: its words become the product, its blobs examples."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    return _json(
        saving_service.confirm_page(mushaf, page_number, data.model_dump(mode="json"), user=current_user(request))
    )


@router.post("/{mushaf_id}/pages/{page_number}/calibration/keep")
def keep_calibration(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: KeepIn) -> JsonResponse:
    """Something changed around the page since it was read, and its Ink still stands: the
    notice about these changes goes. The decisions and the confirmation stay as they are."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    return _json(saving_service.keep_page_as_it_is(mushaf, page_number, data.signature))


# ---------------------------------------------------------------------------
# The library, as Ink's Library mode shows it
# ---------------------------------------------------------------------------
@router.get("/{mushaf_id}/pages/{page_number}/calibration/library")
def get_calibration_library(
    request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, limit: float | None = None
) -> JsonResponse:
    """The mushaf's fingerprint set, kind by kind — or, with ``limit``, the one every
    confirmed page would make at that LIMIT. Stores nothing."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(library_service.serialize_library_view(mushaf, page_number, limit=limit))


@router.get("/{mushaf_id}/calibration/library/keys")
def list_calibration_library_keys(
    request: HttpRequest,
    mushaf_id: uuid.UUID,
    tab: str = "bodies",
    letters: int | None = None,
    first: str = "",
    contains: str = "",
    show: str = "all",
    sort: str = "common",
    page: int = 1,
) -> JsonResponse:
    """The set's keys that pass the filters, a page of them, no pictures."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(
        library_keys.list_library_keys(
            mushaf, tab=tab, letters=letters, first=first, contains=contains, show=show, sort=sort, page=page
        )
    )


@router.get("/{mushaf_id}/calibration/library/key")
def describe_calibration_library_key(request: HttpRequest, mushaf_id: uuid.UUID, key: str) -> JsonResponse:
    """One key's groups, with their pictures."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(library_keys.describe_library_key(mushaf, key))


class CompareIn(DraftIn):
    """The draft as the editor holds it, and the one blob to compare."""

    snapshot_id: str
    blob_id: int
    #: Against the library previewed at this LIMIT; omitted, the one in force.
    limit: float | None = None


@router.post("/{mushaf_id}/pages/{page_number}/calibration/library/compare")
def compare_blob_with_calibration_library(
    request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: CompareIn
) -> JsonResponse:
    """One blob against the library: what it answers, and how far the blob is from
    every kept shape. Stores nothing."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request), write=False)
    return _json(library_service.compare_blob_with_library(mushaf, page_number, data.model_dump(mode="json")))


class LibraryShapeIn(Schema):
    """One shape of the mushaf's fingerprint set: a confirmed page's snapshot and blob."""

    snapshot_id: uuid.UUID
    blob_id: int = Field(ge=0)


class LooksRightIn(LibraryShapeIn):
    looks_right: bool


@router.put("/{mushaf_id}/calibration/library/looks-right")
def set_library_shape_looks_right(request: HttpRequest, mushaf_id: uuid.UUID, data: LooksRightIn) -> JsonResponse:
    """Say a kept shape looks right, or take it back. A looks-right shape is never
    dropped, and a looks-right fingerprint stays one through a Rebuild."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    library_row = fingerprint_updates.set_shape_looks_right(
        mushaf, str(data.snapshot_id), data.blob_id, looks_right=data.looks_right
    )
    return _json({"version": library_row.version})


@router.post("/{mushaf_id}/calibration/library/remove")
def remove_library_shape(request: HttpRequest, mushaf_id: uuid.UUID, data: LibraryShapeIn) -> JsonResponse:
    """Take a badly printed example out of the set; a Rebuild never brings it back."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    library_row = fingerprint_updates.remove_shape_from_library(mushaf, str(data.snapshot_id), data.blob_id)
    return _json({"version": library_row.version})


@router.post("/{mushaf_id}/calibration/library/restore")
def restore_library_shape(request: HttpRequest, mushaf_id: uuid.UUID, data: LibraryShapeIn) -> JsonResponse:
    """Put a removed example back where it fits."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    library_row = fingerprint_updates.restore_removed_shape(mushaf, str(data.snapshot_id), data.blob_id)
    return _json({"version": library_row.version})
