"""Where a browser gets a page's image.

From the storage itself, never through Django: in production that is Cloudflare, which
keeps a copy near the visitor. ``describe_page_images`` tells the app which pages are drawn
and where they are, so that it asks for those directly.

A page that is not drawn yet has no address there. Its address in this API works at any
time, drawn or not, and leads to the image (``get_page_image_url``).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from accounts.models import User
from api.models import Mushaf, Page
from api.services.media_urls import build_media_url
from api.services.page_images.drawing import is_being_drawn
from api.services.page_images.drawing_dispatch import start_drawing_if_needed
from api.services.page_images.kept_images import (
    is_page_drawn,
    keep_image,
    list_drawn_pages,
    name_folder_of_images,
    name_kept_image,
)
from api.services.page_images.open_images import open_page_images
from api.services.page_images.source_pdfs import find_source_pdf_of_mushaf


def get_page_image_url(mushaf: Mushaf, pdf_page: int) -> str | None:
    """The URL of the page's kept image, which is drawn first if it has to be. None when
    page images are not kept."""
    if not settings.KEEP_PAGE_IMAGES:
        return None
    source_pdf = find_source_pdf_of_mushaf(mushaf)
    if not is_page_drawn(source_pdf, pdf_page):
        with open_page_images(mushaf) as pages:
            keep_image(source_pdf, pdf_page, pages.draw(pdf_page))
    return build_media_url(name_kept_image(source_pdf.sha256, pdf_page))


def describe_page_images(mushaf: Mushaf, *, user: User) -> dict:
    """What the app needs to show this mushaf's pages. When its owner asks, the pages that
    are still missing are drawn in the background."""
    description: dict[str, Any] = {
        "is_kept": False,
        "folder_url": None,
        "pdf_page_count": mushaf.pdf_page_count,
        "drawn_pdf_pages": [],
        "is_drawing": False,
        "pdf_url": build_media_url(mushaf.pdf_file.name),
        "moved_pages": find_moved_pages(mushaf),
    }
    if not settings.KEEP_PAGE_IMAGES or not mushaf.pdf_file:
        return description
    source_pdf = find_source_pdf_of_mushaf(mushaf)
    if mushaf.owner_id == user.pk:
        start_drawing_if_needed(source_pdf)
    source_pdf.refresh_from_db()
    # Asked before the list is read: a page drawn in between is then in the list, and "not
    # drawing" is never said beside a list that still lacks the last pages.
    is_drawing = is_being_drawn(source_pdf)
    return {
        **description,
        "is_kept": True,
        "folder_url": build_media_url(name_folder_of_images(source_pdf.sha256)),
        "drawn_pdf_pages": list_drawn_pages(source_pdf),
        "is_drawing": is_drawing,
    }


def find_moved_pages(mushaf: Mushaf) -> dict[int, int]:
    """The mushaf's pages that are not where counting from the first page puts them: page
    number to PDF page."""
    pages = Page.objects.filter(mushaf=mushaf, source_pdf_page__isnull=False)
    return {number: pdf_page for number, pdf_page in pages.values_list("page_number", "source_pdf_page") if pdf_page}
