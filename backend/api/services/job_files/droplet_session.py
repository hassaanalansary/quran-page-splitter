"""The HTTP connection between a job's container and the server that keeps its files."""

from __future__ import annotations

from functools import cache
from urllib.parse import quote

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

#: Seconds to connect, and seconds of silence, before a request counts as failed.
TIMEOUTS = (10, 60)

#: The server is away for up to half a minute when a new version is deployed, and nginx
#: then answers 502. Waits of 0, 2, 4, 8, 16 and 32 seconds outlast that. A GET and a PUT
#: of a whole file change nothing when they are sent twice.
TRY_AGAIN = Retry(total=6, backoff_factor=1, status_forcelist=(502, 503, 504), allowed_methods=("GET", "PUT"))


@cache
def open_droplet_session() -> requests.Session:
    """One session for the whole job: an export makes thousands of small requests, and a
    new TLS connection for each would cost more than the files."""
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=TRY_AGAIN)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def build_droplet_url(path: str) -> str:
    """The server's address of ``path``, such as ``media/mushafs/…/image.png``."""
    return f"{settings.MEDIA_ORIGIN_URL.rstrip('/')}/{quote(path.lstrip('/'))}"
