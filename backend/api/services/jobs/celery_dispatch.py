"""Puts a job on the Celery queue, in Redis.

``dispatch`` calls it for a job of this server, and ``container_dispatch`` for one whose
container could not be started.
"""

from __future__ import annotations

import logging
import uuid

from kombu.exceptions import OperationalError
from ninja.errors import HttpError

from api import i18n
from api.models import ProcessJobStateChoices
from api.services.jobs.progress import record_job_outcome

logger = logging.getLogger(__name__)


def send_new_job_to_celery(job_id: uuid.UUID) -> None:
    """Put a job that was just created on the queue. When the queue cannot be reached,
    nothing will ever run the job: it is settled as ``error``, and the request
    answers 503."""
    try:
        send_job_to_celery(job_id)
    except OperationalError as error:
        logger.exception("Job %s could not be sent to the queue", job_id)
        record_job_outcome(job_id, ProcessJobStateChoices.ERROR, error="The job queue could not be reached.")
        raise HttpError(503, i18n.t("job_queue_unavailable")) from error


def send_job_to_celery(job_id: uuid.UUID) -> None:
    """Put the job's id on the queue. The task id is the job id, so a job is easy to
    find in the worker's log and in Flower. Raises ``kombu.exceptions.OperationalError``
    when the queue cannot be reached."""
    # The tasks import the job system, so they are imported when they are needed.
    from api.tasks import run_job_task

    run_job_task.apply_async(args=[str(job_id)], task_id=str(job_id))
