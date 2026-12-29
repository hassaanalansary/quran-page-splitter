"""Drawings whose container is late or lost: Celery draws the rest, on this server.

A container that draws reports every page, about one a second, and the Worker says when it
ends (``api.views.containers``)::

    silent since it was asked for, 30 s  ─▶ Celery
    ended before the last page           ─▶ another container, twice at the most, then Celery

Whoever draws next gets a ``drawing_id`` of its own. So a container that wakes up after all
hears 410 at its next report, and stops.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from api.models import SourcePdf
from api.services.jobs.container_jobs import CONTAINERS_PER_JOB
from api.services.page_images.drawing import record_sign_of_life
from api.services.page_images.drawing_queue import check_later_if_drawing_is_silent, send_drawing_to_celery

logger = logging.getLogger(__name__)


def give_silent_drawing_to_celery(drawing_id: uuid.UUID) -> bool:
    """False for a drawing that has said something lately, has ended, or was taken over."""
    silent_since = timezone.now() - timedelta(seconds=settings.CONTAINER_START_TIMEOUT_SECONDS)
    drawing = SourcePdf.objects.filter(drawing_id=drawing_id, drawing_seen_at__lt=silent_since).first()
    return drawing is not None and give_drawing_to_celery(drawing, drawing_id)


def decide_if_drawing_gets_another_container(drawing_id: uuid.UUID, *, failures: int) -> bool:
    """Asked when its container has ended. ``failures`` counts the ones that did."""
    drawing = SourcePdf.objects.filter(drawing_id=drawing_id).first()
    if drawing is None:  # every page is drawn, or somebody else is at it
        return False
    if failures >= CONTAINERS_PER_JOB:
        give_drawing_to_celery(drawing, drawing_id)
        return False
    if not record_sign_of_life(drawing.pk, drawing_id):
        return False
    logger.warning("The drawing of PDF %s goes on in another container", drawing.pk)
    check_later_if_drawing_is_silent(drawing_id)
    return True


def give_drawing_to_celery(drawing: SourcePdf, drawing_id: uuid.UUID) -> bool:
    """Of two callers at once, only one gets it: the first one changes the id."""
    new_id = uuid.uuid4()
    rows = SourcePdf.objects.filter(pk=drawing.pk, drawing_id=drawing_id)
    if not rows.update(drawing_id=new_id, drawing_seen_at=timezone.now()):
        return False
    logger.warning("PDF %s is drawn on this server: its container is late or lost", drawing.pk)
    send_drawing_to_celery(drawing.pk, new_id)
    return True
