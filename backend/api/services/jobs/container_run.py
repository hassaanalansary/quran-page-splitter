"""The job of a container: the one it was started for, from claim to outcome.

::

    /start-container-job ─▶ manage.py run_job <job id> ─▶ run_job_of_container ─▶ execute_job

A container runs one job and is gone. ``execute_job`` is the same function the Celery
worker calls. What differs is the worker's name, and how the job hears that its worker
is being stopped.
"""

from __future__ import annotations

import signal
import threading
import uuid

from django.db import connections

from api.services.jobs.container_jobs import name_container_worker
from api.services.jobs.execution import execute_job
from api.services.jobs.worker_events import flag_running_jobs_of_worker


def run_job_of_container(job_id: uuid.UUID) -> None:
    worker_name = name_container_worker(job_id)
    stop_job_on_sigterm(worker_name)
    execute_job(job_id, worker_name)


def stop_job_on_sigterm(worker_name: str) -> None:
    """On SIGTERM, ask the job to stop at its next page. Cloudflare sends it when it needs
    the machine back, 15 minutes before it kills the container.

    The flag is set from a thread. Python runs a signal handler in the middle of whatever
    the main thread is doing, which may be a query, and its connection is then locked.
    """
    signal.signal(
        signal.SIGTERM,
        lambda signum, frame: threading.Thread(target=flag_job_from_its_own_thread, args=(worker_name,)).start(),
    )


def flag_job_from_its_own_thread(worker_name: str) -> None:
    try:
        flag_running_jobs_of_worker(worker_name)
    finally:
        connections.close_all()
