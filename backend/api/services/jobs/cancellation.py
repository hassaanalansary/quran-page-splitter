"""Cancelling a job: at once while it is queued, through a flag once it is running.

A queued job has done nothing yet, so it is settled as ``cancelled`` directly. A
running job is cancelled cooperatively, because there is no safe way to kill a worker
in the middle of a write: the request sets a flag, and the worker reads it between its
units of work. Detection reads it between pages and calibration between lines. The
cost is a delay of at most one unit. The gain is that a cancelled job settles cleanly,
with everything it finished still stored.

The flag is a column and not a ``threading.Event``, because the worker is in another
thread or another process, where a signal held in memory would never arrive.
"""

from __future__ import annotations

import logging
import uuid

from django.db.models import F
from django.utils import timezone
from ninja.errors import HttpError

from api import i18n
from api.models import ProcessJob, ProcessJobStateChoices, RunStatusChoices
from api.services.jobs.queries import Kinds, find_active_job_of_mushaf, list_active_exports_of_mushaf
from api.services.processing import close_run_of_lost_container

logger = logging.getLogger(__name__)


def request_job_cancellation(
    mushaf_id: uuid.UUID, *, kind: Kinds = None, message: str = "no_active_process"
) -> ProcessJob:
    """Cancel the mushaf's queued job, or ask its running job to stop at its next page
    or line. 404, with the ``message`` key, when the mushaf has no such job of that ``kind``."""
    job = find_active_job_of_mushaf(mushaf_id, kind=kind)
    if job is None:
        raise HttpError(404, i18n.t(message))
    return cancel_active_job(job)


def request_export_cancellation(mushaf_id: uuid.UUID, job_id: uuid.UUID) -> ProcessJob:
    """Cancel one export of the mushaf. By its id, as a mushaf may have several. 404 when
    it has no such export queued or running."""
    for job in list_active_exports_of_mushaf(mushaf_id):
        if job.id == job_id:
            return cancel_active_job(job)
    raise HttpError(404, i18n.t("export_not_running"))


def cancel_exports_of_mushaf(mushaf_id: uuid.UUID) -> None:
    """Cancel every export of the mushaf. Detection calls it when it starts: it deletes
    the lines the exports are reading, and their copies would be out of date anyway."""
    for job in list_active_exports_of_mushaf(mushaf_id):
        cancel_active_job(job)


def cancel_active_job(job: ProcessJob) -> ProcessJob:
    """Settle the job if it is still queued, else set its flag. Returns it as it is now."""
    was_queued = cancel_job_before_it_starts(job.id)
    if not was_queued:
        ProcessJob.objects.filter(pk=job.pk).update(cancel_requested=True)
    job.refresh_from_db()
    if was_queued and job.run is not None:  # it waited for its second container
        close_run_of_lost_container(job.run, RunStatusChoices.CANCELLED)
    logger.info("Cancel requested for job %s (mushaf %s), now %s", job.id, job.mushaf_id, job.state)
    return job


def cancel_job_before_it_starts(job_id: uuid.UUID) -> bool:
    """Settle the job as ``cancelled`` if it is still queued. Returns whether it was.

    One conditional ``UPDATE … WHERE state = 'queued'``, the same condition as the
    worker's claim (``claiming.claim_queued_job``). Whichever of the two reaches the
    row first wins, and the other changes nothing: a job is never both cancelled
    here and started there.
    """
    cancelled = ProcessJob.objects.filter(pk=job_id, state=ProcessJobStateChoices.QUEUED).update(
        state=ProcessJobStateChoices.CANCELLED,
        phase="finished",
        cancel_requested=True,
        ended_at=timezone.now(),
        # Only a job that lost its container has been at a page already.
        stopped_on_page=F("current_page"),
        current_page=None,
    )
    return bool(cancelled)


def is_job_cancellation_requested(job_id: uuid.UUID) -> bool:
    """The cancel flag, read fresh from the row. It is what the worker asks between pages.

    It is never cached on a model instance: the point is to see a write that another
    request made, quite possibly in another process.
    """
    return bool(ProcessJob.objects.filter(pk=job_id).values_list("cancel_requested", flat=True).first())
