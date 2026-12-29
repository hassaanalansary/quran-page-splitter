"""How big each page of a PDF is at 300 DPI.

The rows of the drawn pages say it. For a page without one the PDF does, and reading it
from there means having the PDF on this machine, so that is left until it is needed.
"""

from __future__ import annotations

import logging

from api.models import Mushaf, PdfPageImage
from api.services.files.local_copies import get_local_path
from core.pdf import page_sizes

logger = logging.getLogger(__name__)


class PageSizes:
    def __init__(self, mushaf: Mushaf) -> None:
        self.mushaf = mushaf
        rows = PdfPageImage.objects.filter(source_pdf__sha256=mushaf.pdf_sha256)
        self.known: dict[int, tuple[int, int]] = {
            pdf_page: (width, height) for pdf_page, width, height in rows.values_list("pdf_page", "width", "height")
        }
        self.is_pdf_read = False

    def find(self, pdf_page: int) -> tuple[int, int] | None:
        """``(width, height)`` in pixels. None for a page the PDF does not have."""
        if pdf_page not in self.known and not self.is_pdf_read:
            self.is_pdf_read = True
            self.known |= self.read_from_pdf()
        return self.known.get(pdf_page)

    def read_from_pdf(self) -> dict[int, tuple[int, int]]:
        try:
            return page_sizes(str(get_local_path(self.mushaf.pdf_file.name)))
        except Exception:  # an unreadable PDF costs the page sizes, never the export
            logger.warning("Could not read the page sizes of %s from its PDF", self.mushaf.pk, exc_info=True)
            return {}
