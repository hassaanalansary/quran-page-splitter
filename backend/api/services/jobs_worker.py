"""Asks the jobs Worker for a container. The Worker is ours, on Cloudflare (``jobs-worker/``).

::

    POST <JOBS_WORKER_URL>/jobs/<job id>           a container that runs the job
    POST <JOBS_WORKER_URL>/drawings/<drawing id>   a container that draws the pages of a PDF

It answers 202 once it has asked Cloudflare for the container, before that is up. How the
container ends, it tells ``api.views.containers``. Both ways carry the same token.
"""

from __future__ import annotations

from typing import Any

import requests
from django.conf import settings

#: A person waits for this answer.
SECONDS_TO_WAIT_FOR_THE_WORKER = 10


def ask_worker_for_container(path: str, *, task: dict[str, Any] | None = None) -> None:
    """Raises ``requests.RequestException`` for every answer but 202, and for none. A
    redirect is not followed: it would turn the POST into a GET, and a login page would
    then answer 200."""
    response = requests.post(
        f"{settings.JOBS_WORKER_URL}/{path}",
        json=task,
        headers={"Authorization": f"Bearer {settings.JOBS_WORKER_TOKEN}"},
        timeout=SECONDS_TO_WAIT_FOR_THE_WORKER,
        allow_redirects=False,
    )
    if response.status_code != requests.codes.accepted:
        raise requests.HTTPError(f"the jobs Worker answered {response.status_code}", response=response)
