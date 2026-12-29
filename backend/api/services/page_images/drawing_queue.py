"""The Celery messages about drawings. When the queue does not answer, that is logged and no
more: a page that nobody drew is drawn when somebody opens it.

The tasks import this package, so they are imported here when they are needed.
"""

from __future__ import annotations

import logging
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)


def send_drawing_to_celery(source_pdf_id: uuid.UUID, drawing_id: uuid.UUID) -> None:
    from api.tasks import draw_pages_task

    try:
        draw_pages_task.apply_async(args=[str(source_pdf_id), str(drawing_id)])
    except Exception:
        logger.exception("The drawing of PDF %s could not be put on the queue", source_pdf_id)


def check_later_if_drawing_is_silent(drawing_id: uuid.UUID) -> None:
    from api.tasks import rescue_late_drawing_task

    try:
        # A second more, so that the time is really up when the message arrives.
        rescue_late_drawing_task.apply_async(
            args=[str(drawing_id)], countdown=settings.CONTAINER_START_TIMEOUT_SECONDS + 1
        )
    except Exception:
        logger.exception("Nobody will look after drawing %s if its container is late", drawing_id)
