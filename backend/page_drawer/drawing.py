"""The steps, from the download to the last page.

Drawing keeps the processor busy, and an upload only waits for the network. So the uploads
run on threads beside the drawing, and a page costs the longer of the two, not their sum.
"""

from __future__ import annotations

import logging
import tempfile
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import fitz  # PyMuPDF

from core.pdf import open_document, render_page_from
from page_drawer.drawing_order import order_pages_to_draw
from page_drawer.page_images import read_png_size, upload_page_image
from page_drawer.pdf_download import download_pdf
from page_drawer.reports import report_drawn_page, report_end, report_page_count, report_start
from page_drawer.task import DrawingTask
from page_drawer.unusable_pdf import UnusablePdfError

logger = logging.getLogger(__name__)

#: Also the most pages that wait in memory, at a few MB each.
UPLOADS_AT_ONCE = 4


def draw_pages_of_pdf(task: DrawingTask) -> None:
    """Draw every page that is not drawn yet, and report each one once it can be read."""
    started_at = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        pdf_path = Path(folder) / "mushaf.pdf"
        report_start(task.report_url)
        download_pdf(task.pdf_url, task.pdf_sha256, pdf_path)
        page_count = count_pages_of_usable_pdf(pdf_path)
        drawn_pages = report_page_count(task.report_url, page_count)
        logger.info("%d pages, %d drawn already (%.1f s)", page_count, len(drawn_pages), time.monotonic() - started_at)

        pages_to_draw = order_pages_to_draw(page_count, drawn_pages)
        started_at = time.monotonic()
        draw_and_upload_pages(pdf_path, pages_to_draw, task)
    report_end(task.report_url)
    seconds = time.monotonic() - started_at
    logger.info(
        "Drew %d pages in %.0f s (%.2f s a page)", len(pages_to_draw), seconds, seconds / max(len(pages_to_draw), 1)
    )


def count_pages_of_usable_pdf(pdf_path: Path) -> int:
    """Raises ``UnusablePdfError`` for a file that has no page to draw."""
    try:
        with open_document(str(pdf_path)) as document:
            if document.needs_pass:
                raise UnusablePdfError(UnusablePdfError.NEEDS_PASSWORD)
            if not document.is_pdf:  # MuPDF opens images and other formats too
                raise UnusablePdfError(UnusablePdfError.NOT_A_PDF)
            page_count = int(document.page_count)
    except fitz.FileDataError as error:
        raise UnusablePdfError(UnusablePdfError.NOT_A_PDF) from error
    if page_count == 0:
        raise UnusablePdfError(UnusablePdfError.NO_PAGES)
    return page_count


def draw_and_upload_pages(pdf_path: Path, pages_to_draw: list[int], task: DrawingTask) -> None:
    with open_document(str(pdf_path)) as document, ThreadPoolExecutor(UPLOADS_AT_ONCE) as upload_threads:
        uploads: deque[Future[None]] = deque()
        for pdf_page in pages_to_draw:
            if len(uploads) == UPLOADS_AT_ONCE:
                uploads.popleft().result()  # waits for the oldest, and raises what it raised
            try:
                png = render_page_from(document, pdf_page)
            except Exception:
                # One bad page must not keep the others from being drawn.
                logger.exception("Page %d could not be drawn", pdf_page)
                continue
            uploads.append(upload_threads.submit(upload_and_report_page, task, pdf_page, png))
        for upload in uploads:
            upload.result()


def upload_and_report_page(task: DrawingTask, pdf_page: int, png: bytes) -> None:
    """In this order: a reported page is one that a browser may ask for."""
    upload_page_image(task.page_images_url, pdf_page, png)
    report_drawn_page(task.report_url, pdf_page, read_png_size(png))
