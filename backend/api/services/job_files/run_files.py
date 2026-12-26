"""Sends what a processing run left on its container's disk: its log, and the debug images
of a page it could not read. Anywhere but in a container the files are where they belong,
and this does nothing.

They explain a run. They are not its result, so a file the server did not take is logged,
and the run goes on.
"""

from __future__ import annotations

import logging
from pathlib import Path

import requests
from django.conf import settings

from api.services.job_files.upload import upload_job_file

logger = logging.getLogger(__name__)


def send_run_log(name: str, path: Path) -> None:
    """``name`` is what the run's row holds: ``runs/<token>.log``."""
    send_file_of_run(name, path)


def send_run_debug_images(paths: list[str]) -> None:
    media_root = Path(settings.MEDIA_ROOT).resolve()
    for path in paths:
        send_file_of_run(Path(path).resolve().relative_to(media_root).as_posix(), Path(path))


def send_file_of_run(name: str, path: Path) -> None:
    if not settings.MEDIA_ORIGIN_URL:
        return
    try:
        upload_job_file(name, path)
    except (requests.RequestException, OSError) as error:
        logger.warning("%s stays in the container: %s", name, error)
