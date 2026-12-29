"""Starts the drawing of a PDF's pages, beside the jobs.

It is not a job of the job system: nobody waits for it, and it must not stop its user from
starting one. ``PAGE_DRAWING_RUNNER`` says where it runs. "container" gives it a container
of its own (``container_drawing``). Empty, it runs where the jobs do. With Celery it then
gives way: after each turn of half a minute it goes to the end of the queue, so a job never
waits long for it::

    the setup page asks which pages are drawn
        └─ pages missing, and nobody at it ─▶ start_drawing_if_needed
             ├─ a container ─▶ … until none is left
             └─ the queue ─▶ one turn ─▶ the queue ─▶ … until none is left
"""

from __future__ import annotations

import logging
import threading
import uuid

from django.conf import settings
from django.db import connections, transaction

from api.models import SourcePdf
from api.services.jobs.dispatch import CELERY, CONTAINER, INLINE, choose_job_runner
from api.services.page_images.container_drawing import draw_in_container
from api.services.page_images.drawing import claim_drawing, draw_until_done
from api.services.page_images.drawing_queue import send_drawing_to_celery

logger = logging.getLogger(__name__)


def start_drawing_if_needed(source_pdf: SourcePdf) -> bool:
    """Have the missing pages drawn, unless there are none or somebody is at it."""
    drawing_id = claim_drawing(source_pdf) if settings.KEEP_PAGE_IMAGES else None
    if drawing_id is None:
        return False
    transaction.on_commit(lambda: hand_over_drawing(source_pdf.pk, drawing_id))
    return True


def hand_over_drawing(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    drawing_runner = choose_drawing_runner()
    if drawing_runner == INLINE:
        draw_until_done(source_pdf_id, drawing_id)
    elif drawing_runner == CONTAINER:
        draw_in_container(source_pdf_id, drawing_id)
    elif drawing_runner == CELERY:
        send_drawing_to_celery(source_pdf_id, drawing_id)
    else:
        threading.Thread(target=draw_on_thread, args=(source_pdf_id, drawing_id), daemon=True).start()


def choose_drawing_runner() -> str:
    if settings.PROCESS_JOBS_INLINE or not settings.PAGE_DRAWING_RUNNER:
        return choose_job_runner()
    return str(settings.PAGE_DRAWING_RUNNER)


def draw_on_thread(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    try:
        draw_until_done(source_pdf_id, drawing_id)
    except Exception:
        logger.exception("The drawing of PDF %s stopped", source_pdf_id)
    finally:
        # A thread opens database connections of its own, and nothing else closes them.
        connections.close_all()
