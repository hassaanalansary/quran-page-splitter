# ruff: noqa: B008  -- Ninja's File() is meant to be used in a parameter default
"""Finalize (cut layer), transparent line-PNG export, and the work bundle."""

import uuid

from django.http import FileResponse, HttpRequest, HttpResponseRedirect
from ninja import File, Router, Schema
from ninja.files import UploadedFile
from pydantic import Field

from api.auth import current_user
from api.common import EraseStrokeSchema, RectSchema
from api.models import LinePngDpiChoices, LinePngSizeChoices
from api.services import bundle as bundle_service
from api.services import editing as editing_service
from api.services import export as export_service
from api.services import mushaf as mushaf_service
from api.services.exports.export_page import export_lines as export_lines_of_page
from api.views.exports import redirect_to_copy
from api.views.pages import PageDataOut

router = Router(tags=["finalize"])


class LineFinalizeSchema(Schema):
    line_number: int
    bbox_override: RectSchema | None = None
    erase_strokes: list[EraseStrokeSchema] = Field(default_factory=list)
    # None leaves the line's switch as it is.
    erase_edge_ink: bool | None = None


class FinalizeIn(Schema):
    lines: list[LineFinalizeSchema] = Field(default_factory=list)
    # The padding most of the lines and of the sura headers now carry, and the
    # checked mark: each left as it is when not given.
    line_padding: int | None = None
    sura_header_padding: int | None = None
    lines_finalized: bool | None = None


class ExportedLineSchema(Schema):
    line_number: int
    line_png: str


class ExportOut(Schema):
    page_number: int
    exported: int
    lines: list[ExportedLineSchema]


class ImportWarningsOut(Schema):
    bounds_differ: bool = False
    page_count_differs: bool = False


class ImportOut(Schema):
    pages_imported: int
    lines_imported: int
    source_name: str = ""
    warnings: ImportWarningsOut


@router.post("/{mushaf_id}/pages/{page_number}/finalize", response=PageDataOut)
def finalize(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: FinalizeIn) -> dict:
    return editing_service.save_finalize(
        user=current_user(request),
        mushaf_id=mushaf_id,
        page_number=page_number,
        line_edits=[line.model_dump() for line in data.lines],
        line_padding=data.line_padding,
        sura_header_padding=data.sura_header_padding,
        lines_finalized=data.lines_finalized,
    )


class LinesFinalizedIn(Schema):
    finalized: bool


class LinesFinalizedOut(Schema):
    page_number: int
    lines_finalized: bool


@router.put("/{mushaf_id}/pages/{page_number}/lines-finalized", response=LinesFinalizedOut)
def mark_lines_finalized(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int, data: LinesFinalizedIn) -> dict:
    """Mark a page's line cuts finished, or not finished again — the Finalize tracker."""
    return editing_service.mark_lines_finalized(
        user=current_user(request), mushaf_id=mushaf_id, page_number=page_number, finalized=data.finalized
    )


@router.post("/{mushaf_id}/pages/{page_number}/export-lines", response=ExportOut)
def export_lines(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> dict:
    return export_lines_of_page(user=current_user(request), mushaf_id=mushaf_id, page_number=page_number)


@router.get("/{mushaf_id}/lines.zip")
def download_lines_zip(
    request: HttpRequest,
    mushaf_id: uuid.UUID,
    page: int | None = None,
    size: LinePngSizeChoices | None = None,
    dpi: LinePngDpiChoices | None = None,
) -> FileResponse | HttpResponseRedirect:
    """The line PNGs as a zip: one page's stored images, or the whole mushaf's finished
    copy (``size`` and ``dpi`` pick one; the newest without them)."""
    user = current_user(request)
    if page is None:
        return redirect_to_copy(mushaf_service.get_mushaf(mushaf_id, user=user), "lines_zip", size=size, dpi=dpi)
    filename, buffer = export_service.build_lines_zip_of_page(user=user, mushaf_id=mushaf_id, page_number=page)
    return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/zip")


@router.get("/{mushaf_id}/bundle")
def download_bundle(request: HttpRequest, mushaf_id: uuid.UUID) -> FileResponse:
    """The mushaf's work as a portable zip (schema mushaf-work/v2).

    Carries the geometry and templates but not the PDF — it names the PDF by
    sha256 instead, and import refuses unless the target was built from it.
    """
    filename, buffer = bundle_service.build_mushaf_bundle(mushaf_id, user=current_user(request))
    return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/zip")


@router.post("/{mushaf_id}/import", response=ImportOut)
def import_bundle(
    request: HttpRequest,
    mushaf_id: uuid.UUID,
    file: UploadedFile = File(...),
    replace: bool = False,
) -> dict:
    """Apply a work bundle to this mushaf. Refuses on a PDF-hash mismatch."""
    return bundle_service.apply_bundle(mushaf_id, file, user=current_user(request), replace=replace)
