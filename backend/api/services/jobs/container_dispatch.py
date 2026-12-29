"""Starts a Cloudflare Container for a job, by asking the jobs Worker for one.

::

    dispatch_job ─ on commit ─▶ POST <JOBS_WORKER_URL>/jobs/<job id>
                                  ├ 202              a container starts, and claims the job
                                  │                  (not within 30 s: ``late_containers``)
                                  └ anything else    the job goes to Celery, on this server

The Worker gets the job's id and nothing else, as Celery does. The container it starts
runs ``manage.py run_job <job id>`` (``container_run``).
"""

from __future__ import annotations

import logging
import uuid

import requests

from api.services.jobs.celery_dispatch import send_new_job_to_celery
from api.services.jobs.late_containers import check_later_if_container_is_late, move_queued_job_to_droplet
from api.services.jobs_worker import ask_worker_for_container

logger = logging.getLogger(__name__)


def send_new_job_to_container(job_id: uuid.UUID) -> None:
    """Start a container for a job that was just created. When none can be started, the
    job runs on this server instead: slower, but it runs."""
    try:
        ask_worker_for_container(f"jobs/{job_id}")
    except requests.RequestException as error:
        logger.warning("Job %s runs on this server: no container was started for it (%s)", job_id, error)
        # A call that timed out may have started one all the same, and it has the job.
        if move_queued_job_to_droplet(job_id):
            send_new_job_to_celery(job_id)
    else:
        check_later_if_container_is_late(job_id)
