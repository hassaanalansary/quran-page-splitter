"""The pages of one mushaf's PDF, for code that needs the pictures themselves.

::

    with open_page_images(mushaf) as pages:
        png = pages.load(5)

The PDF is opened only when a page has to be drawn, and then once for all of them. A run
over a mushaf whose pages are all drawn never touches the PDF.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import fitz  # PyMuPDF
from django.conf import settings

from api.models import Mushaf, SourcePdf
from api.services.files.local_copies import get_local_path
from api.services.page_images.kept_images import keep_image, read_kept_image
from api.services.page_images.source_pdfs import find_source_pdf_of_mushaf
from core.pdf import cut_out_page, render_page_from


class OpenPageImages:
    """Made by ``open_page_images``."""

    def __init__(self, mushaf: Mushaf) -> None:
        self.mushaf = mushaf
        #: None when page images are not kept.
        self.source_pdf: SourcePdf | None = find_source_pdf_of_mushaf(mushaf) if settings.KEEP_PAGE_IMAGES else None
        self.document: fitz.Document | None = None

    def load(self, pdf_page: int) -> bytes:
        """One page as a PNG at 300 DPI: the kept one, or drawn now, and kept."""
        if self.source_pdf is None:
            return self.draw(pdf_page)
        png = read_kept_image(self.source_pdf, pdf_page)
        if png is None:
            png = self.draw(pdf_page)
            keep_image(self.source_pdf, pdf_page, png)
        return png

    def draw(self, pdf_page: int) -> bytes:
        if self.document is None:
            self.document = fitz.open(str(get_local_path(self.mushaf.pdf_file.name)))
        return render_page_from(self.document, pdf_page)

    def close(self) -> None:
        if self.document is not None:
            self.document.close()


@contextmanager
def open_page_images(mushaf: Mushaf) -> Iterator[OpenPageImages]:
    pages = OpenPageImages(mushaf)
    try:
        yield pages
    finally:
        pages.close()


def load_page_image(mushaf: Mushaf, pdf_page: int) -> bytes:
    """One page, for code that needs only one."""
    with open_page_images(mushaf) as pages:
        return pages.load(pdf_page)


def load_page_as_pdf(mushaf: Mushaf, pdf_page: int) -> bytes:
    """One page as a PDF of its own, for a browser that draws the page itself while its
    image is not ready."""
    return cut_out_page(str(get_local_path(mushaf.pdf_file.name)), pdf_page)
