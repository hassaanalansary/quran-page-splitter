"""Hands a queued job to whatever runs it, one of four:

``celery``     a Celery worker, in its own process. The job's id goes to the queue in
               Redis, and the job waits there while every worker slot is busy. The run
               survives a restart of the web process.
``thread``     a thread of this web process. No extra service, and no queue: a job
               that finds every slot busy is refused (``admission``).
``inline``     the request itself. For the tests and the debug commands: the job has
               settled by the time the call returns.
``container``  a Cloudflare Container started for this one job. No queue either: a job
               over the limit is refused. It needs the jobs Worker, and when that does
               not answer the job goes to Celery (``container_dispatch``).

The setting ``JOB_RUNNER`` picks the runner of the short jobs, and ``LONG_JOB_RUNNER``
that of the long ones: detection, the calibration batch and the export. While
``LONG_JOB_RUNNER`` is empty, ``JOB_RUNNER`` has them all.

Only the job's id is handed over. The worker claims the row and reads the rest from it.
"""

from __future__ import annotations

import os
import socket
import threading
import uuid

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connections, transaction
from django.utils import timezone

from api.models import ProcessJob
from api.services.jobs.celery_dispatch import send_new_job_to_celery
from api.services.jobs.container_dispatch import send_new_job_to_container
from api.services.jobs.execution import execute_job

CELERY = "celery"
THREAD = "thread"
INLINE = "inline"
CONTAINER = "container"
JOB_RUNNERS = (CELERY, THREAD, INLINE, CONTAINER)

#: What ``claimed_by_worker`` says for a job that ran inside the request.
INLINE_WORKER_NAME = "inline"


def dispatch_job(job: ProcessJob, *, job_runner: str | None = None) -> ProcessJob:
    """Set the job going and return its row as it stands right after.

    ``job_runner`` is one of ``JOB_RUNNERS``. Left out, the settings decide
    (``choose_job_runner``).

    Every worker but the request itself reads the row through its own database
    connection, so the job is handed over only once the transaction that created it has
    committed. Outside a transaction that is at once.
    """
    job_runner = job_runner or choose_job_runner()
    if job_runner == INLINE:
        execute_job(job.id, INLINE_WORKER_NAME)
    elif job_runner == THREAD:
        transaction.on_commit(lambda: start_worker_thread(job.id))
    elif job_runner == CELERY:
        transaction.on_commit(lambda: send_new_job_to_celery(job.id))
    elif job_runner == CONTAINER:
        ProcessJob.objects.filter(pk=job.pk).update(runs_in_container=True, dispatched_at=timezone.now())
        transaction.on_commit(lambda: send_new_job_to_container(job.id))
    else:
        raise ImproperlyConfigured(f"A job's runner must be one of {JOB_RUNNERS}, not {job_runner!r}.")
    job.refresh_from_db()
    return job


def choose_job_runner() -> str:
    """The job runner the settings ask for. ``PROCESS_JOBS_INLINE`` wins over
    ``JOB_RUNNER``: it is how a test makes every job settle inside its request."""
    if settings.PROCESS_JOBS_INLINE:
        return INLINE
    return str(settings.JOB_RUNNER)


def choose_long_job_runner() -> str:
    """The runner of the three long kinds of job: detection, the calibration batch and the
    export. Emptying ``LONG_JOB_RUNNER`` brings them back to ``JOB_RUNNER``."""
    if settings.PROCESS_JOBS_INLINE or not settings.LONG_JOB_RUNNER:
        return choose_job_runner()
    return str(settings.LONG_JOB_RUNNER)


def start_worker_thread(job_id: uuid.UUID) -> None:
    threading.Thread(target=execute_job_on_worker_thread, args=(job_id,), daemon=True).start()


def execute_job_on_worker_thread(job_id: uuid.UUID) -> None:
    """Run the job, then close this thread's database connections. Each thread opens
    its own, and nothing else closes them when a daemon thread ends."""
    try:
        execute_job(job_id, name_worker_thread())
    finally:
        connections.close_all()


def name_worker_thread() -> str:
    """The worker name of a thread of this web process: ``thread@host:pid``."""
    return f"thread@{socket.gethostname()}:{os.getpid()}"
