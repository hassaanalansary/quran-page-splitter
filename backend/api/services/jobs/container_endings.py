"""What becomes of a job when its container has ended.

The Worker watches each container and says when it ends (``api.views.containers``), mostly
within a second. Most jobs are settled by then. For one that is not, the answer tells the
Worker whether to start another container::

    never claimed        ─▶ Celery takes it, now
    somebody cancelled   ─▶ cancelled
    lost, 1st or 2nd     ─▶ another container, which goes on from the next page
    lost for the 3rd     ─▶ interrupted, with a message

The new container finds the job as the old one left it: queued, with its run and its report.
"""

from __future__ import annotations

import logging
import uuid

from django.utils import timezone

from api.models import ProcessJob, ProcessJobStateChoices, RunStatusChoices
from api.services.jobs.container_jobs import CONTAINERS_PER_JOB, name_container_worker
from api.services.jobs.late_containers import check_later_if_container_is_late, give_unclaimed_job_to_celery
from api.services.jobs.progress import record_job_outcome
from api.services.processing import close_run_of_lost_container

logger = logging.getLogger(__name__)


def decide_if_job_gets_another_container(job_id: uuid.UUID, *, failures: int) -> bool:
    """``failures`` is how many of the job's containers ended by themselves so far, this one
    included. One that Cloudflare took back is not counted."""
    if give_unclaimed_job_to_celery(job_id):
        logger.warning("Job %s runs on this server: its container ended before it took the job", job_id)
        return False
    job = ProcessJob.objects.filter(
        pk=job_id, state=ProcessJobStateChoices.RUNNING, claimed_by_worker=name_container_worker(job_id)
    ).first()
    if job is None:
        return False
    if job.cancel_requested:
        settle_lost_job(job, ProcessJobStateChoices.CANCELLED, RunStatusChoices.CANCELLED)
        return False
    if failures >= CONTAINERS_PER_JOB:
        settle_lost_job(
            job,
            ProcessJobStateChoices.INTERRUPTED,
            RunStatusChoices.INTERRUPTED,
            error=f"The machine running this job stopped {failures} times.",
        )
        return False
    return put_job_back_in_queue(job_id)


def settle_lost_job(job: ProcessJob, state: str, run_status: str, *, error: str = "") -> None:
    logger.warning("Job %s ends as %s: its container is gone", job.id, state)
    if job.run is not None:
        close_run_of_lost_container(job.run, run_status)
    # The page it was at. "Resume from here" starts there.
    record_job_outcome(job.id, state, error=error, stopped_on_page=job.current_page)


def put_job_back_in_queue(job_id: uuid.UUID) -> bool:
    waiting_again = ProcessJob.objects.filter(pk=job_id, state=ProcessJobStateChoices.RUNNING).update(
        state=ProcessJobStateChoices.QUEUED,
        phase="starting",
        claimed_by_worker="",
        dispatched_at=timezone.now(),
    )
    if waiting_again:
        logger.warning("Job %s goes on in another container", job_id)
        check_later_if_container_is_late(job_id)
    return bool(waiting_again)
