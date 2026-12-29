"""Jobs whose container does not come: they go to Celery, on this server.

A container claims its job within seconds. One that has not done so after
``CONTAINER_START_TIMEOUT_SECONDS`` is given up. If it comes later after all, that does no
harm: only one of the two can claim the job (``claiming.claim_queued_job``).

Two things look for such jobs. A Celery message that arrives when the time is up, so that
it works while nobody has the app open. And every poll of a job's state, which still works
when that message is lost or waits behind another job.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from kombu.exceptions import OperationalError

from api.models import ProcessJob, ProcessJobStateChoices
from api.services.jobs.celery_dispatch import send_job_to_celery

logger = logging.getLogger(__name__)


def check_later_if_container_is_late(job_id: uuid.UUID) -> None:
    # The tasks import the job system, so they are imported when they are needed.
    from api.tasks import rescue_late_jobs_task

    try:
        # A second more, so that the time is really up when the message arrives.
        rescue_late_jobs_task.apply_async(countdown=settings.CONTAINER_START_TIMEOUT_SECONDS + 1)
    except OperationalError:
        logger.exception("Nobody but a poll will look after job %s if its container is late", job_id)


def give_late_jobs_to_celery() -> int:
    """Every job whose container was asked for too long ago. Returns how many there were."""
    asked_before = timezone.now() - timedelta(seconds=settings.CONTAINER_START_TIMEOUT_SECONDS)
    late_jobs = ProcessJob.objects.filter(
        state=ProcessJobStateChoices.QUEUED, runs_in_container=True, dispatched_at__lt=asked_before
    )
    given = 0
    for job_id in late_jobs.values_list("id", flat=True):
        if give_unclaimed_job_to_celery(job_id):
            logger.warning("Job %s runs on this server: its container did not start in time", job_id)
            given += 1
    return given


def give_unclaimed_job_to_celery(job_id: uuid.UUID) -> bool:
    """False when somebody has the job already, and when the queue cannot be reached: then
    it stays where it is, for the next one who looks."""
    if not move_queued_job_to_droplet(job_id):
        return False
    try:
        send_job_to_celery(job_id)
    except OperationalError:
        logger.exception("Job %s could not be sent to the queue", job_id)
        ProcessJob.objects.filter(pk=job_id, state=ProcessJobStateChoices.QUEUED).update(runs_in_container=True)
        return False
    return True


def move_queued_job_to_droplet(job_id: uuid.UUID) -> bool:
    """Count the job as this server's from now on. False when it is not waiting for a
    container any more. Of two callers at once, only one gets True."""
    waiting = ProcessJob.objects.filter(pk=job_id, state=ProcessJobStateChoices.QUEUED, runs_in_container=True)
    return bool(waiting.update(runs_in_container=False, dispatched_at=timezone.now()))
