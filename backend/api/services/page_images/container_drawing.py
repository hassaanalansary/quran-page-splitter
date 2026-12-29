"""Draws the pages of a PDF in a container of its own: the small image of ``page_drawer``.

::

    draw_in_container ─▶ the Worker ─▶ a container ─┬─ GET the PDF, PUT the pages ─▶ R2
                                                    └─ one report a page ─▶ record_drawn_page

The container has no keys. The Worker passes its requests on, to R2 and to here.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

import requests
from django.db import IntegrityError

from api.models import PdfPageImage, SourcePdf
from api.services.files.stored_files import get_file_storage
from api.services.jobs_worker import ask_worker_for_container
from api.services.page_images.drawing import end_drawing, record_sign_of_life
from api.services.page_images.drawing_queue import check_later_if_drawing_is_silent, send_drawing_to_celery
from api.services.page_images.kept_images import list_drawn_pages, name_folder_of_images, name_kept_image

logger = logging.getLogger(__name__)


class DrawingNotWantedError(Exception):
    """The PDF was deleted, or another drawing has taken over."""


@dataclass(frozen=True)
class DrawnPage:
    """What a container says about a page it has drawn and stored."""

    pdf_page: int
    width: int
    height: int


def draw_in_container(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    """On this server instead when no container can be started."""
    source_pdf = SourcePdf.objects.get(pk=source_pdf_id)
    try:
        ask_worker_for_container(f"drawings/{drawing_id}", task=describe_drawing(source_pdf))
    except requests.RequestException as error:
        logger.warning("PDF %s is drawn on this server: no container was started (%s)", source_pdf_id, error)
        send_drawing_to_celery(source_pdf_id, drawing_id)
    else:
        check_later_if_drawing_is_silent(drawing_id)


def describe_drawing(source_pdf: SourcePdf) -> dict[str, Any]:
    """What the Worker needs to know. The names are those of the files in the bucket."""
    return {
        "pdf": source_pdf.file.name,
        "pdf_sha256": source_pdf.sha256,
        "pages_folder": name_folder_of_images(source_pdf.sha256),
    }


def find_reported_drawing(drawing_id: uuid.UUID) -> SourcePdf:
    """The PDF that this drawing is at. The report also counts as a sign of life. Raises
    ``DrawingNotWantedError``, which makes the container stop."""
    source_pdf = SourcePdf.objects.filter(drawing_id=drawing_id).first()
    if source_pdf is None or not record_sign_of_life(source_pdf.pk, drawing_id):
        raise DrawingNotWantedError
    return source_pdf


def list_pages_drawn_before(drawing_id: uuid.UUID) -> list[int]:
    return list_drawn_pages(find_reported_drawing(drawing_id))


def record_drawn_page(drawing_id: uuid.UUID, page: DrawnPage) -> None:
    source_pdf = find_reported_drawing(drawing_id)
    try:
        PdfPageImage.objects.get_or_create(
            source_pdf=source_pdf, pdf_page=page.pdf_page, defaults={"width": page.width, "height": page.height}
        )
    except IntegrityError as error:  # the PDF was deleted a moment ago
        get_file_storage().delete(name_kept_image(source_pdf.sha256, page.pdf_page))
        raise DrawingNotWantedError from error


def end_reported_drawing(drawing_id: uuid.UUID, *, problem: str = "") -> None:
    """Every page was tried, or the PDF can't be drawn at all. Neither is tried again."""
    source_pdf = find_reported_drawing(drawing_id)
    if problem:
        logger.error("PDF %s cannot be drawn: %s", source_pdf.pk, problem)
    end_drawing(source_pdf.pk, drawing_id)
