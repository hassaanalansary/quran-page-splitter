"""The job of a container: the one it was started for, from claim to outcome.

::

    /start-container-job ─▶ manage.py run_job <job id> ─▶ run_job_of_container ─▶ execute_job

A container runs one job and is gone. ``execute_job`` is the same function the Celery
worker calls. What differs is the worker's name, what happens when the machine is taken
back (``container_stop``), and a lost database: it is reached through a tunnel, and a tunnel
may drop in the middle of a page. That is not the job's fault, so the job is not settled.
The process ends with an error, and another container goes on (``container_endings``).
"""

from __future__ import annotations

import uuid

from django.db import InterfaceError, OperationalError

from api.services.jobs.container_jobs import name_container_worker
from api.services.jobs.container_stop import stop_at_next_page_on_sigterm
from api.services.jobs.execution import execute_job


def run_job_of_container(job_id: uuid.UUID) -> None:
    stop_at_next_page_on_sigterm()
    execute_job(job_id, name_container_worker(job_id), errors_that_end_the_worker=(OperationalError, InterfaceError))
