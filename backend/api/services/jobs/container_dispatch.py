"""Starts a Cloudflare Container for a job, by asking the jobs Worker for one.

::

    dispatch_job ─ on commit ─▶ POST <JOBS_WORKER_URL>/jobs/<job id>
                                  ├ 202              a container starts, and claims the job
                                  └ anything else    the job goes to Celery, on this server

The Worker gets the job's id and nothing else, as Celery does. The container it starts
runs ``manage.py run_job <job id>`` (``container_run``).
"""

from __future__ import annotations

import logging
import uuid

import requests
from django.conf import settings

from api.models import ProcessJob, ProcessJobStateChoices
from api.services.jobs.celery_dispatch import send_new_job_to_celery

logger = logging.getLogger(__name__)

#: A person waits for this answer. The Worker says yes before the container is up.
SECONDS_TO_WAIT_FOR_THE_WORKER = 10


def send_new_job_to_container(job_id: uuid.UUID) -> None:
    """Start a container for a job that was just created. When none can be started, the
    job runs on this server instead: slower, but it runs."""
    try:
        ask_worker_for_container(job_id)
    except requests.RequestException as error:
        logger.warning("Job %s runs on this server: no container was started for it (%s)", job_id, error)
        if move_queued_job_to_droplet(job_id):
            send_new_job_to_celery(job_id)


def ask_worker_for_container(job_id: uuid.UUID) -> None:
    """Raises ``requests.RequestException`` for every answer but 202, and for none. A
    redirect is not followed: it would turn the POST into a GET, and a login page would
    then answer 200."""
    response = requests.post(
        f"{settings.JOBS_WORKER_URL}/jobs/{job_id}",
        headers={"Authorization": f"Bearer {settings.JOBS_WORKER_TOKEN}"},
        timeout=SECONDS_TO_WAIT_FOR_THE_WORKER,
        allow_redirects=False,
    )
    if response.status_code != requests.codes.accepted:
        raise requests.HTTPError(f"the jobs Worker answered {response.status_code}", response=response)


def move_queued_job_to_droplet(job_id: uuid.UUID) -> bool:
    """Count the job as this server's from now on. False when it is no longer waiting: a
    call that timed out may have started a container all the same, and it has the job. If
    that container comes a moment later, only one of the two can claim the job."""
    moved = ProcessJob.objects.filter(pk=job_id, state=ProcessJobStateChoices.QUEUED).update(runs_in_container=False)
    return bool(moved)
