"""The images of a mushaf's pages: which ones are drawn, and the way to any one of them."""

import uuid

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from ninja import Router, Schema

from api.auth import current_user
from api.models import Mushaf
from api.services.mushaf import find_pdf_page, get_mushaf
from api.services.page_images.open_images import load_page_as_pdf, load_page_image
from api.services.page_images.page_urls import describe_page_images, get_page_image_url

router = Router(tags=["page images"])


class PageImagesOut(Schema):
    #: False when the server draws a page each time it is asked for. Every page then comes
    #: from ``/pages/{page_number}/image``.
    is_kept: bool
    #: Where the drawn pages are: ``{folder_url}/0005.png`` is the PDF's fifth page.
    folder_url: str | None
    pdf_page_count: int
    drawn_pdf_pages: list[int]
    #: Whether the missing ones are being drawn now, and so whether to ask again.
    is_drawing: bool
    #: Page number to PDF page, for the pages that are not where counting puts them.
    moved_pages: dict[int, int]


@router.get("/{mushaf_id}/page-images", response=PageImagesOut)
def page_images(request: HttpRequest, mushaf_id: uuid.UUID) -> dict:
    user = current_user(request)
    return describe_page_images(get_mushaf(mushaf_id, user=user, write=False), user=user)


@router.get("/{mushaf_id}/pages/{page_number}/image")
def page_image(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> HttpResponse:
    mushaf = get_mushaf(mushaf_id, user=current_user(request), write=False)
    return send_page_image(mushaf, find_pdf_page(mushaf, page_number))


@router.get("/{mushaf_id}/pages/{page_number}/pdf")
def page_as_pdf(request: HttpRequest, mushaf_id: uuid.UUID, page_number: int) -> HttpResponse:
    """The page as a PDF of its own, which the browser draws while the image is not ready.

    Not the whole PDF from the storage: to show one page of it, the browser would have to
    read every page's entry, and in a scan those are spread over the whole file."""
    mushaf = get_mushaf(mushaf_id, user=current_user(request), write=False)
    return HttpResponse(load_page_as_pdf(mushaf, find_pdf_page(mushaf, page_number)), content_type="application/pdf")


def send_page_image(mushaf: Mushaf, pdf_page: int) -> HttpResponse:
    """The way to the kept image, drawn now if it has to be. The image itself when images
    are not kept."""
    url = get_page_image_url(mushaf, pdf_page)
    if url is not None:
        return HttpResponseRedirect(url)
    return HttpResponse(load_page_image(mushaf, pdf_page), content_type="image/png")
