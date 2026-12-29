"""How a job leaves its container when Cloudflare wants the machine back.

Cloudflare sends SIGTERM, and kills the container 15 minutes later. The job then stops at
its next page, without settling, and the container ends with an exit code of its own. Django
starts another container for it, and the job goes on there (``container_endings``)::

    SIGTERM ─▶ the page at hand is finished ─▶ exit code 75 ─▶ a new container, next page

A Celery worker that is stopped does something else: ``worker_events``.
"""

from __future__ import annotations

import logging
import signal

logger = logging.getLogger(__name__)

#: "Try again later", in the list of exit codes that mail programs once agreed on. The
#: Worker knows it too (jobs-worker/src/container-keeper.ts): such an end is no failure.
EXIT_CODE_OF_A_STOPPED_CONTAINER = 75


class StopRequest:
    """Whether this process was told to stop."""

    was_received = False


def stop_at_next_page_on_sigterm() -> None:
    signal.signal(signal.SIGTERM, lambda signum, frame: note_stop_request())


def note_stop_request() -> None:
    StopRequest.was_received = True


def leave_job_if_container_must_stop() -> None:
    """The long jobs call it before each page. Ends the process, not the job: nothing on
    the way out settles it, because ``SystemExit`` is not an ``Exception``."""
    if StopRequest.was_received:
        logger.warning("Cloudflare wants this machine back. The job goes on in another container.")
        raise SystemExit(EXIT_CODE_OF_A_STOPPED_CONTAINER)
