"""The rules that refuse a job before it exists.

Every ``start_…_job`` in ``kinds/`` calls all three, in this order, before anything
else. Once the row exists the response has gone, and a refusal could only show up as
a failed job. An export is the exception: it holds no mushaf and has limits of its own
(``export_admission``), and shares only the last rule.

==========================  ============================  ===============================  ====
Rule                        On this server                In a container                   Over
==========================  ============================  ===============================  ====
One active job per mushaf   none                          none                             409
Active jobs per user        ``MAX_ACTIVE_JOBS_PER_USER``  ``MAX_CONTAINER_JOBS_PER_USER``  429
Room for one more job       ``MAX_QUEUED_JOBS``           ``CONTAINER_JOB_SLOTS``          429
==========================  ============================  ===============================  ====

"Active" is queued or running. The jobs of this server and those in containers are
counted apart: a batch in a container must not stop its user from processing one page
of another mushaf here.

Jobs *running* at once on this server are not refused at all: the worker runs
``JOB_WORKER_SLOTS`` of them and the rest wait their turn. Where nothing can wait (a
thread, the request itself, a container) a job is refused for want of a slot.

A limit set to 0 is switched off.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db.models import QuerySet
from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import ProcessJob, ProcessJobKindChoices
from api.services.jobs.dispatch import CELERY, CONTAINER, choose_job_runner
from api.services.jobs.queries import find_job_holding_mushaf
from api.services.jobs.queue import count_queued_jobs
from api.services.jobs.states import TERMINAL_STATES


def refuse_if_mushaf_has_active_job(mushaf_id: uuid.UUID) -> None:
    """409 if this mushaf already has a job that is queued or running, **of any kind**
    but an export.

    Two detection jobs would race over the same ``Page`` rows and the same sura and
    aya carry-over. A detection job beside a calibration job is worse than a race:
    ``write_coords_to_page`` deletes the page's ``Line`` rows while calibration is
    reading them and taking their snapshots. So a mushaf has one job at a time,
    whatever the two kinds are. An export writes nothing the others read, so it may run
    beside them, and detection cancels it (``cancellation.cancel_exports_of_mushaf``).
    """
    if find_job_holding_mushaf(mushaf_id) is not None:
        raise HttpError(409, i18n.t("process_already_running"))


def refuse_if_user_has_too_many_jobs(user: User | None, job_runner: str | None = None) -> None:
    """429 if this user already has ``MAX_ACTIVE_JOBS_PER_USER`` jobs queued or running on
    this server, or ``MAX_CONTAINER_JOBS_PER_USER`` in containers.

    One user must not fill the queue, nor run up the bill. A job with no user, such as one
    a management command starts, is not counted against anyone. Exports are counted apart
    (``export_admission``): one must not stop its user from processing pages.

    ``job_runner`` is the runner this job will be dispatched to. Left out, the settings
    decide, as they do in ``dispatch.dispatch_job``.
    """
    in_container = (job_runner or choose_job_runner()) == CONTAINER
    limit = settings.MAX_CONTAINER_JOBS_PER_USER if in_container else settings.MAX_ACTIVE_JOBS_PER_USER
    if user is None or not limit:
        return
    active_jobs = list_active_jobs(runs_in_container=in_container).filter(requested_by=user)
    if active_jobs.exclude(kind=ProcessJobKindChoices.LINE_EXPORT).count() >= limit:
        raise HttpError(429, i18n.t("too_many_jobs_for_user", count=limit))


def refuse_if_queue_is_full(job_runner: str | None = None) -> None:
    """429 if one more job would have nowhere to wait.

    Behind a Celery worker, ``MAX_QUEUED_JOBS`` jobs may wait for a slot. A thread or
    the request itself starts a job at once, so there the queue holds nothing: with
    every one of the ``JOB_WORKER_SLOTS`` taken, the job is refused. A container starts at
    once too, and there may be ``CONTAINER_JOB_SLOTS`` of them.

    The engines are CPU-bound, so more jobs at once on this server does not mean more work
    done. It means every job gets slower. In containers it does, but each one costs money.
    The jobs are counted in the table, because the limits have to hold across every web
    process.
    """
    job_runner = job_runner or choose_job_runner()
    if job_runner == CELERY:
        limit = settings.MAX_QUEUED_JOBS
        if limit and count_queued_jobs() >= limit:
            raise HttpError(429, i18n.t("job_queue_full"))
        return
    in_container = job_runner == CONTAINER
    slots = settings.CONTAINER_JOB_SLOTS if in_container else settings.JOB_WORKER_SLOTS
    if slots and list_active_jobs(runs_in_container=in_container).count() >= slots:
        raise HttpError(429, i18n.t("too_many_jobs"))


def list_active_jobs(*, runs_in_container: bool) -> QuerySet[ProcessJob]:
    """Every job queued or running in containers, or on this server. Of any kind."""
    return ProcessJob.objects.filter(runs_in_container=runs_in_container).exclude(state__in=TERMINAL_STATES)
