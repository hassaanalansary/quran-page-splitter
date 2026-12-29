"""The public gallery — the only routes reachable without a session.

Kept as its own router rather than opening up `/api/mushafs/*` per-operation, so
that every anonymous-readable endpoint in the project is visible in one file.
The router is registered with ``auth=None``; the two owner-only operations
(publish/unpublish) opt back in explicitly.
"""

import json
import uuid
from datetime import datetime

from django.http import FileResponse, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from ninja import Router, Schema
from ninja.security import django_auth

from api.auth import current_user, optional_user
from api.models import LinePngDpiChoices, LinePngSizeChoices
from api.services import cloning as cloning_service
from api.services import export as export_service
from api.services import gallery as gallery_service
from api.services import gallery_pages as gallery_pages_service
from api.services import mushaf as mushaf_service
from api.services import sample_page as sample_page_service
from api.services.exports.describe import describe_exports_for_visitor, serialize_export_job
from api.services.exports.settings import ExportSettings
from api.services.jobs.kinds.line_export import start_visitor_export_job
from api.views.exports import ExportJobOut, MushafExportsOut, redirect_to_copy, send_data_zip_of_page
from api.views.page_images import send_page_image
from api.views.pages import PageSummaryOut

router = Router(tags=["gallery"])


class GalleryItemOut(Schema):
    id: uuid.UUID
    name: str
    description: str = ""
    qiraa: str | None = None
    logical_page_count: int
    processed_page_count: int
    reviewed_page_count: int
    thumbnail_url: str | None = None
    published_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    owner_name: str
    #: True when the caller is signed in as this mushaf's author.
    is_owner: bool = False


class GalleryDetailOut(GalleryItemOut):
    visibility: str
    pdf_page_count: int
    first_quran_pdf_page: int
    last_quran_pdf_page: int
    line_count: int
    exported_line_count: int


class QiraaFacetOut(Schema):
    name: str
    name_arabic: str
    count: int


class GalleryFacetsOut(Schema):
    #: Entries under the search and completed filters, whatever the qiraa.
    all: int
    qiraat: list[QiraaFacetOut]


class GalleryListOut(Schema):
    total: int
    items: list[GalleryItemOut]
    facets: GalleryFacetsOut


class PublishIn(Schema):
    description: str | None = None


class GalleryExportsOut(MushafExportsOut):
    #: Visitors may make a copy, in any size and resolution that has none yet.
    visitor_can_export: bool


class VisitorExportIn(Schema):
    line_png_size: LinePngSizeChoices
    line_png_dpi: LinePngDpiChoices


class DuplicateOut(Schema):
    id: uuid.UUID
    name: str


@router.get("", response=GalleryListOut, auth=None)
def list_gallery(
    request: HttpRequest,
    qiraa: str | None = None,
    q: str | None = None,
    completed: bool = False,
    sort: gallery_service.GallerySort = "published",
    limit: int = 24,
    offset: int = 0,
) -> dict:
    """Published mushafs. Open to everyone.

    ``q`` searches the name, qiraa and author; ``completed`` keeps the fully
    reviewed ones; ``sort`` is newest first, the most complete first, or by name.
    """
    return gallery_service.list_published(
        user=optional_user(request),
        qiraa=qiraa,
        search=q,
        completed=completed,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/sample-page", auth=None)
def sample_page(request: HttpRequest) -> HttpResponse:
    """The landing page's sample: a random finished page of a published mushaf, with
    what the viewer reads for a page and its approved Ink. 204 when no page is
    finished, and the landing page leaves the section out."""
    payload = sample_page_service.build_sample_page()
    if payload is None:
        response = HttpResponse(status=204)
    else:
        response = JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = sample_page_service.SAMPLE_CACHE_CONTROL
    return response


@router.get("/{mushaf_id}", response=GalleryDetailOut, auth=None)
def gallery_detail(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    return gallery_service.get_published(mushaf_id, user=optional_user(request))


@router.get("/{mushaf_id}/coordinates", auth=None)
def gallery_coordinates(request: HttpRequest, mushaf_id: uuid.UUID) -> HttpResponse:
    """The aya-coordinates JSON (schema aya-bbox/v1) for a published mushaf."""
    filename, doc = export_service.coordinates_json(mushaf_id, user=optional_user(request))
    response = HttpResponse(
        json.dumps(doc, ensure_ascii=False, indent=2),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@router.get("/{mushaf_id}/lines.zip", auth=None)
def gallery_lines_zip(
    request: HttpRequest,
    mushaf_id: uuid.UUID,
    page: int | None = None,
    size: LinePngSizeChoices | None = None,
    dpi: LinePngDpiChoices | None = None,
) -> FileResponse | HttpResponseRedirect:
    """The line PNGs of a published mushaf as a zip: one page's stored images, or the
    whole mushaf's finished copy (``size`` and ``dpi`` pick one; the newest without them)."""
    user = optional_user(request)
    if page is None:
        mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
        return redirect_to_copy(mushaf, "lines_zip", size=size, dpi=dpi)
    filename, buffer = export_service.build_lines_zip_of_page(user=user, mushaf_id=mushaf_id, page_number=page)
    return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/zip")


@router.get("/{mushaf_id}/export.zip", auth=None)
def gallery_export(
    request: HttpRequest,
    mushaf_id: uuid.UUID,
    page: int | None = None,
    images: bool = True,
    maps: bool = True,
    size: LinePngSizeChoices | None = None,
    dpi: LinePngDpiChoices | None = None,
) -> HttpResponse:
    """The full data export (schema mushaf-export/v2) of a published mushaf: one page made
    on request, or the whole mushaf's finished copy, always with images and maps."""
    user = optional_user(request)
    if page is None:
        mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
        return redirect_to_copy(mushaf, "data_zip", size=size, dpi=dpi)
    return send_data_zip_of_page(mushaf_id, user=user, page_number=page, images=images, maps=maps)


@router.get("/{mushaf_id}/exports", response=GalleryExportsOut, auth=None)
def gallery_exports(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    """The finished copies of a published mushaf, the exports being made, and whether a
    visitor may make more."""
    return describe_exports_for_visitor(mushaf_service.get_mushaf(mushaf_id, user=optional_user(request), write=False))


@router.post("/{mushaf_id}/exports", response={202: ExportJobOut}, auth=None)
def start_gallery_export(request: HttpRequest, mushaf_id: uuid.UUID, data: VisitorExportIn) -> tuple[int, dict]:
    """Make a copy of a published mushaf's reviewed pages, in the size and resolution the
    visitor picked. The copy is then there for everyone. 409 when there is one already."""
    user = optional_user(request)
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    job = start_visitor_export_job(mushaf, ExportSettings(data.line_png_size, data.line_png_dpi), user=user)
    return 202, serialize_export_job(job)


@router.get("/{mushaf_id}/pages", response=list[PageSummaryOut], auth=None)
def gallery_pages(request: HttpRequest, response: HttpResponse, mushaf_id: uuid.UUID) -> list[dict]:
    """Every processed page's summary (ayat, lines, suras), for the viewer's page
    picker and "go to sura"."""
    pages, cache_control = gallery_pages_service.list_published_pages(mushaf_id, user=optional_user(request))
    response["Cache-Control"] = cache_control
    return pages


@router.get("/{mushaf_id}/pages/{page_number}/image", auth=None)
def gallery_page_image(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> HttpResponse:
    """A page's scan, rendered at the 300 dpi every coordinate is measured in."""
    mushaf, pdf_page, cache_control = gallery_pages_service.find_published_pdf_page(
        mushaf_id, page_number, user=optional_user(request)
    )
    response = send_page_image(mushaf, pdf_page)
    response["Cache-Control"] = cache_control
    return response


@router.get("/{mushaf_id}/pages/{page_number}", auth=None)
def gallery_page(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> JsonResponse:
    """Everything the read-only viewer draws for one page: its ``mushaf-export/v2``
    document (docs/EXPORT_FORMAT.md), its line images' URLs, and its ayat's text and
    endings. Returned as built, without a schema: the export's format is the contract."""
    payload, cache_control = gallery_pages_service.build_published_page(
        mushaf_id, page_number, user=optional_user(request)
    )
    response = JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = cache_control
    return response


@router.post("/{mushaf_id}/duplicate", response={201: DuplicateOut}, auth=django_auth)
def duplicate(request: HttpRequest, mushaf_id: uuid.UUID) -> tuple[int, dict]:
    """Copy a published mushaf into your own account.

    Requires a session — unlike browsing and downloading, this writes rows that
    have to belong to someone.
    """
    copy = cloning_service.duplicate_by_id(mushaf_id, owner=current_user(request))
    return 201, {"id": copy.id, "name": copy.name}
