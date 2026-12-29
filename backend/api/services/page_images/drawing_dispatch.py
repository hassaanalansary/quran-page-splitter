"""Starts the drawing of a PDF's pages on this server, beside the jobs.

It is not a job of the job system: nobody waits for it, and it must not stop its user from
starting one. With Celery it gives way: after each turn of half a minute it goes to the end
of the queue, so a job never waits long for it::

    the setup page asks which pages are drawn
        └─ pages missing, and nobody at it ─▶ start_drawing_if_needed
             └─ the queue ─▶ one turn ─▶ the queue ─▶ … until none is left
"""

from __future__ import annotations

import logging
import threading
import uuid

from django.conf import settings
from django.db import connections, transaction

from api.models import SourcePdf
from api.services.jobs.dispatch import CELERY, INLINE, choose_job_runner
from api.services.page_images.drawing import claim_drawing, draw_until_done
from api.tasks import draw_pages_task

logger = logging.getLogger(__name__)


def start_drawing_if_needed(source_pdf: SourcePdf) -> bool:
    """Have the missing pages drawn, unless there are none or somebody is at it."""
    drawing_id = claim_drawing(source_pdf) if settings.KEEP_PAGE_IMAGES else None
    if drawing_id is None:
        return False
    transaction.on_commit(lambda: hand_over_drawing(source_pdf.pk, drawing_id))
    return True


def hand_over_drawing(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    """To Celery, or to a thread where the jobs run in threads too. When the queue does not
    answer, that is logged and no more: a page nobody drew is drawn when it is opened."""
    job_runner = choose_job_runner()
    if job_runner == INLINE:
        draw_until_done(source_pdf_id, drawing_id)
    elif job_runner == CELERY:
        try:
            draw_pages_task.apply_async(args=[str(source_pdf_id), str(drawing_id)])
        except Exception:
            logger.exception("The drawing of PDF %s could not be put on the queue", source_pdf_id)
    else:
        threading.Thread(target=draw_on_thread, args=(source_pdf_id, drawing_id), daemon=True).start()


def draw_on_thread(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    try:
        draw_until_done(source_pdf_id, drawing_id)
    except Exception:
        logger.exception("The drawing of PDF %s stopped", source_pdf_id)
    finally:
        # A thread opens database connections of its own, and nothing else closes them.
        connections.close_all()
