"""One page's stored image.

The row (``PdfPageImage``) is what says that a page is drawn, never the storage itself:
asking R2 whether a file exists is a request, and a browser that asks for an image too
early gets a 404 that Cloudflare then repeats to everyone for minutes.
"""

from __future__ import annotations

import io

from django.db import IntegrityError
from PIL import Image

from api.models import PdfPageImage, SourcePdf
from api.services.files.stored_files import get_file_storage, read_stored_file, save_stored_file
from page_drawer.page_images import name_page_image


def name_kept_image(sha256: str, pdf_page: int) -> str:
    """``pages/<sha>/0005.png``."""
    return f"{name_folder_of_images(sha256)}/{name_page_image(pdf_page)}"


def name_folder_of_images(sha256: str) -> str:
    return f"pages/{sha256}"


def is_page_drawn(source_pdf: SourcePdf, pdf_page: int) -> bool:
    return PdfPageImage.objects.filter(source_pdf=source_pdf, pdf_page=pdf_page).exists()


def list_drawn_pages(source_pdf: SourcePdf) -> list[int]:
    rows = PdfPageImage.objects.filter(source_pdf=source_pdf).order_by("pdf_page")
    return list(rows.values_list("pdf_page", flat=True))


def forget_missing_images(source_pdf: SourcePdf) -> int:
    """Delete the rows whose file is not in the storage, so that those pages are drawn
    again. Returns how many. Needed after the files moved to another storage: the page
    images don't move with them."""
    folder = name_folder_of_images(source_pdf.sha256)
    stored = {stored.name for stored in get_file_storage().list_files(folder)}
    missing = [page for page in list_drawn_pages(source_pdf) if name_kept_image(source_pdf.sha256, page) not in stored]
    PdfPageImage.objects.filter(source_pdf=source_pdf, pdf_page__in=missing).delete()
    return len(missing)


def read_kept_image(source_pdf: SourcePdf, pdf_page: int) -> bytes | None:
    """None for a page that is not drawn yet, or whose file has gone missing."""
    if not is_page_drawn(source_pdf, pdf_page):
        return None
    return read_stored_file(name_kept_image(source_pdf.sha256, pdf_page))


def keep_image(source_pdf: SourcePdf, pdf_page: int, png: bytes) -> bool:
    """Store the image, then its row. False when the PDF was deleted in the meantime: the
    image is then deleted again. Two processes that drew the same page store the same
    bytes, so it does not matter which one is last."""
    name = name_kept_image(source_pdf.sha256, pdf_page)
    with Image.open(io.BytesIO(png)) as image:
        width, height = image.size
    save_stored_file(name, png)
    try:
        PdfPageImage.objects.get_or_create(
            source_pdf=source_pdf, pdf_page=pdf_page, defaults={"width": width, "height": height}
        )
    except IntegrityError:
        get_file_storage().delete(name)
        return False
    return True
