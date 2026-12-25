"""A mushaf's export copies, for its owner: list them, make one, stop one being made,
delete one.

The gallery's own endpoints, for visitors, are in ``api.views.gallery`` with everything
else that needs no session. They answer with the schemas below.
"""

import uuid
from datetime import datetime

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils.http import content_disposition_header
from ninja import Router, Schema

from accounts.models import User
from api.auth import current_user
from api.models import LinePngDpiChoices, LinePngSizeChoices, Mushaf
from api.services import mushaf as mushaf_service
from api.services.exports.copies import delete_export_copy, find_export_copy
from api.services.exports.data_zip import build_data_zip_of_page
from api.services.exports.describe import describe_exports_of_mushaf, serialize_export_job
from api.services.jobs.cancellation import request_export_cancellation
from api.services.jobs.kinds.line_export import start_line_export_job

router = Router(tags=["exports"])


class ExportCopyOut(Schema):
    """One finished copy: two zips made with the same settings."""

    id: uuid.UUID
    line_png_size: LinePngSizeChoices
    line_png_dpi: LinePngDpiChoices
    page_count: int
    exported_at: datetime
    #: The mushaf was edited after this copy was made.
    is_outdated: bool
    lines_zip_url: str
    lines_zip_bytes: int
    data_zip_url: str
    data_zip_bytes: int


class ExportJobOut(Schema):
    """One export being made, or the last one that ended."""

    id: uuid.UUID
    #: As in ``processing.JobOut``: queued, running, completed, cancelled, error, interrupted.
    state: str
    #: ``starting`` / ``rendering`` / ``saving`` / ``finished``.
    phase: str
    queue_position: int | None = None
    line_png_size: LinePngSizeChoices
    line_png_dpi: LinePngDpiChoices
    total: int
    pages_saved: int
    #: The page that could not be exported, when that is why the export failed.
    stopped_on_page: int | None = None
    cancel_requested: bool = False
    requested_at: datetime
    run_started_at: datetime | None = None
    ended_at: datetime | None = None


class MushafExportsOut(Schema):
    copies: list[ExportCopyOut]
    running: list[ExportJobOut]
    #: The export asked for last, whatever became of it. Null when there was none.
    latest: ExportJobOut | None = None


class ExportIn(Schema):
    #: Only the reviewed pages, or every processed one.
    reviewed_only: bool = True


@router.get("/{mushaf_id}/exports", response=MushafExportsOut)
def list_exports(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    """The copies ready to download, and the exports running. The client polls it while
    one runs."""
    return describe_exports_of_mushaf(mushaf_service.get_mushaf(mushaf_id, user=current_user(request)))


@router.post("/{mushaf_id}/exports", response={202: ExportJobOut})
def start_export(request: HttpRequest, mushaf_id: uuid.UUID, data: ExportIn) -> tuple[int, dict]:
    """Make a copy with the settings saved on the mushaf, replacing the one made with the
    same settings before. Returns at once with its job. Asking again for an export that is
    already running returns that one."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    job = start_line_export_job(mushaf, reviewed_only=data.reviewed_only, user=current_user(request))
    return 202, serialize_export_job(job)


@router.post("/{mushaf_id}/exports/{job_id}/cancel", response=ExportJobOut)
def cancel_export(request: HttpRequest, mushaf_id: uuid.UUID, job_id: uuid.UUID) -> dict:
    """Stop an export at its next page, a visitor's too. No copy is stored. 404 when it is
    no longer running."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=current_user(request))
    return serialize_export_job(request_export_cancellation(mushaf.id, job_id))


@router.delete("/{mushaf_id}/exports/{copy_id}", response={204: None})
def delete_export(request: HttpRequest, mushaf_id: uuid.UUID, copy_id: uuid.UUID) -> tuple[int, None]:
    """Delete one finished copy, a visitor's too, with both its zips. The other copies and
    the line images shown in the app stay."""
    delete_export_copy(mushaf_service.get_mushaf(mushaf_id, user=current_user(request)), copy_id)
    return 204, None


def redirect_to_copy(
    mushaf: Mushaf, zip_field: str, *, size: LinePngSizeChoices | None, dpi: LinePngDpiChoices | None
) -> HttpResponseRedirect:
    """To the finished ``lines_zip`` or ``data_zip`` of the newest copy, or of the newest
    one of that ``size`` and ``dpi``. For the public links that name no copy."""
    copy = find_export_copy(mushaf, line_png_size=size, line_png_dpi=dpi)
    return HttpResponseRedirect(getattr(copy, zip_field).url)


def send_data_zip_of_page(
    mushaf_id: uuid.UUID, *, user: User | None, page_number: int, images: bool, maps: bool
) -> HttpResponse:
    """One page's ``export.zip``, made on request."""
    filename, data = build_data_zip_of_page(mushaf_id, user=user, page_number=page_number, images=images, maps=maps)
    response = HttpResponse(data, content_type="application/zip")
    # Through Django's helper: a mushaf's name is often Arabic, which a plain
    # ``filename="…"`` cannot carry in a header.
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=filename)
    return response
