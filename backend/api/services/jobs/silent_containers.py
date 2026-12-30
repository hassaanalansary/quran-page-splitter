"""Containers that run and do nothing. A container is paid for until it ends.

One that ends by itself needs nothing from here. One that hangs would go on for hours, so
the Worker asks about each of its containers once a minute (``api.views.containers``)::

    the job's row moved lately            ─▶ let it work
    no sign of life for 3 minutes         ─▶ stop it; the job goes on in another container
    the job is somebody else's, or gone   ─▶ stop it

``CONTAINER_SILENCE_TIMEOUT_SECONDS`` is shorter than ``JOB_HEARTBEAT_TIMEOUT_SECONDS``, by
more than the Worker's minute. The other way round, the job would be ``interrupted`` before
a new container could take it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from api.models import ProcessJob, ProcessJobStateChoices, SourcePdf
from api.services.jobs.container_jobs import name_container_worker


def is_job_container_at_work(job_id: uuid.UUID) -> bool:
    has_moved_lately = Q(claimed_by_worker=name_container_worker(job_id), heartbeat_at__gte=find_oldest_allowed_sign())
    is_about_to_claim = Q(
        state=ProcessJobStateChoices.QUEUED, runs_in_container=True, dispatched_at__gte=find_oldest_allowed_sign()
    )
    return ProcessJob.objects.filter(has_moved_lately | is_about_to_claim, pk=job_id).exists()


def is_drawing_container_at_work(drawing_id: uuid.UUID) -> bool:
    """Whoever takes a drawing over gets an id of its own, and the end of a drawing deletes
    the id. So an unknown one is nobody's work."""
    return SourcePdf.objects.filter(drawing_id=drawing_id, drawing_seen_at__gte=find_oldest_allowed_sign()).exists()


def find_oldest_allowed_sign() -> datetime:
    return timezone.now() - timedelta(seconds=settings.CONTAINER_SILENCE_TIMEOUT_SECONDS)
