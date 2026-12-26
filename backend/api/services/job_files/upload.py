"""Sends one file that a job wrote to the server that keeps it."""

from __future__ import annotations

from pathlib import Path

import requests
from django.conf import settings

from api.services.job_files.droplet_session import TIMEOUTS, build_droplet_url, open_droplet_session

#: Which job a file belongs to. The server takes files for a running job only.
JOB_ID_HEADER = "X-Job-Id"


def upload_job_file(name: str, path: Path) -> None:
    """Store ``path`` on the server as ``name`` (``receive.store_job_file`` says which names
    it takes). Raises ``requests.RequestException`` when the server did not take it."""
    with path.open("rb") as handle:
        response = open_droplet_session().put(
            build_droplet_url(f"api/internal/job-files/{name}"),
            data=handle,
            headers={
                "Authorization": f"Bearer {settings.JOB_FILES_TOKEN}",
                JOB_ID_HEADER: settings.CONTAINER_JOB_ID,
                "Content-Type": "application/octet-stream",
            },
            timeout=TIMEOUTS,
            allow_redirects=False,
        )
    if response.status_code != requests.codes.no_content:
        raise requests.HTTPError(
            f"The server did not take {name}: {response.status_code} {response.text[:200]}", response=response
        )
