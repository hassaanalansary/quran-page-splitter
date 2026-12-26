"""Fetches one media file from the server to the container's own disk."""

from __future__ import annotations

import errno
import os
import uuid
from pathlib import Path

import requests
from django.conf import settings

from api.services.job_files.droplet_session import TIMEOUTS, build_droplet_url, open_droplet_session

BYTES_PER_READ = 1024 * 1024


def download_media_file(name: str, destination: Path) -> None:
    """Save the server's ``/media/<name>`` as ``destination``. ``FileNotFoundError`` when
    the server has no such file, as opening a missing local file would raise.

    ``/media/`` is public, so this carries no token. The file is written under another
    name and then moved, so half a file is never taken for a whole one.
    """
    url = build_droplet_url(f"{settings.MEDIA_URL}{name}")
    with open_droplet_session().get(url, stream=True, timeout=TIMEOUTS) as response:
        if response.status_code == requests.codes.not_found:
            raise FileNotFoundError(errno.ENOENT, "The server has no such media file", name)
        response.raise_for_status()
        destination.parent.mkdir(parents=True, exist_ok=True)
        unfinished = destination.with_name(f"{destination.name}.{uuid.uuid4().hex}.part")
        try:
            with unfinished.open("wb") as handle:
                for chunk in response.iter_content(BYTES_PER_READ):
                    handle.write(chunk)
            os.replace(unfinished, destination)
        finally:
            unfinished.unlink(missing_ok=True)
