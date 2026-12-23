"""Keeps a job's heartbeat going through one long step that reports nothing itself."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from django.db import connections

from api.services.jobs.progress import record_job_progress

#: Well inside ``JOB_HEARTBEAT_TIMEOUT_SECONDS``.
SECONDS_BETWEEN_HEARTBEATS = 60


@contextmanager
def keep_job_alive(job_id: uuid.UUID) -> Iterator[None]:
    """Record a heartbeat every minute until the block ends.

    For a step with no progress to record, such as sending a gigabyte to R2 in one call.
    Over a slow line that may take longer than the heartbeat timeout, and the job would
    be marked ``interrupted`` while it is still working. Everywhere else a job reports
    its own progress, which says more: that it moves, not only that it lives.
    """
    stop = threading.Event()
    heart = threading.Thread(target=record_heartbeats, args=(job_id, stop), daemon=True)
    heart.start()
    try:
        yield
    finally:
        stop.set()
        heart.join()


def record_heartbeats(job_id: uuid.UUID, stop: threading.Event) -> None:
    try:
        while not stop.wait(SECONDS_BETWEEN_HEARTBEATS):
            record_job_progress(job_id)
    finally:
        # A thread opens database connections of its own, and nothing else closes them.
        connections.close_all()
