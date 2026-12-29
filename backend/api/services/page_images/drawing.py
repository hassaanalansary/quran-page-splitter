"""Draws all the pages of a PDF, in turns.

A turn draws for half a minute. A drawing may be cut off between two turns or in the middle
of one, and there may even be two for the same PDF: Celery was restarted and lost the first,
or two people opened the PDF. So a drawing has an id, on the PDF's row:

* each start writes a new ``drawing_id`` there (``claim_drawing``), and a turn that finds
  another id stops;
* each page moves ``drawing_seen_at`` on. A drawing that has been silent for two minutes
  counts as dead, and the next one may start;
* the pages that are drawn already are skipped, so a new drawing goes on from there.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from api.models import SourcePdf
from api.services.files.local_copies import get_local_path
from api.services.page_images.kept_images import keep_image, list_drawn_pages
from core.pdf import open_document, render_page_from
from page_drawer.drawing_order import order_pages_to_draw

logger = logging.getLogger(__name__)

SECONDS_PER_TURN = 30
#: A page takes about a second. A turn may also wait behind the jobs that are running.
SECONDS_OF_SILENCE_ALLOWED = 120


def claim_drawing(source_pdf: SourcePdf) -> uuid.UUID | None:
    """A new ``drawing_id``, or None when there is nothing to do: every page is drawn, or
    another drawing is at it. The check and the claim are one ``UPDATE``, so of two callers
    at once only one gets an id."""
    drawing_id = uuid.uuid4()
    claimed = (
        SourcePdf.objects.filter(pk=source_pdf.pk, page_count__isnull=False, drawing_ended_at__isnull=True)
        .filter(Q(drawing_seen_at__isnull=True) | Q(drawing_seen_at__lt=find_oldest_sign_of_life()))
        .update(drawing_id=drawing_id, drawing_seen_at=timezone.now())
    )
    return drawing_id if claimed else None


def reopen_drawing(source_pdf: SourcePdf) -> None:
    """Let a PDF whose drawing has ended be drawn again: pages are missing after all."""
    SourcePdf.objects.filter(pk=source_pdf.pk).update(drawing_id=None, drawing_seen_at=None, drawing_ended_at=None)


def is_being_drawn(source_pdf: SourcePdf) -> bool:
    return (
        source_pdf.drawing_ended_at is None
        and source_pdf.drawing_seen_at is not None
        and source_pdf.drawing_seen_at >= find_oldest_sign_of_life()
    )


def find_oldest_sign_of_life() -> datetime:
    return timezone.now() - timedelta(seconds=SECONDS_OF_SILENCE_ALLOWED)


def draw_until_done(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    while draw_for_one_turn(source_pdf_id, drawing_id):
        pass


def draw_for_one_turn(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID, *, seconds: float = SECONDS_PER_TURN) -> bool:
    """Draw missing pages until the time is up. Returns whether another turn is needed."""
    started_at = time.monotonic()
    source_pdf = SourcePdf.objects.filter(pk=source_pdf_id, drawing_id=drawing_id).first()
    if source_pdf is None or source_pdf.page_count is None:
        return False
    pages_to_draw = order_pages_to_draw(source_pdf.page_count, set(list_drawn_pages(source_pdf)))
    if pages_to_draw:
        with open_document(str(get_local_path(source_pdf.file.name))) as document:
            for pdf_page in pages_to_draw:
                if not record_sign_of_life(source_pdf_id, drawing_id):
                    return False
                if time.monotonic() - started_at > seconds:
                    return True
                try:
                    png = render_page_from(document, pdf_page)
                except Exception:
                    # One bad page must not keep the others from being drawn. Whoever opens
                    # it gets the error then.
                    logger.exception("Page %d of PDF %s could not be drawn", pdf_page, source_pdf_id)
                    continue
                if not keep_image(source_pdf, pdf_page, png):
                    return False
    end_drawing(source_pdf_id, drawing_id)
    return False


def record_sign_of_life(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> bool:
    """False when the PDF was deleted, or another drawing has taken over."""
    rows = SourcePdf.objects.filter(pk=source_pdf_id, drawing_id=drawing_id)
    return bool(rows.update(drawing_seen_at=timezone.now()))


def end_drawing(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    rows = SourcePdf.objects.filter(pk=source_pdf_id, drawing_id=drawing_id)
    if rows.update(drawing_id=None, drawing_ended_at=timezone.now()):
        logger.info("The pages of PDF %s are drawn", source_pdf_id)
