"""One HTTP request, sent again when the network or the other side fails for a moment.

The standard library is enough for this, and it keeps the image small.
"""

from __future__ import annotations

import http.client
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable

logger = logging.getLogger(__name__)

SECONDS_BEFORE_EACH_RETRY = (1, 3, 10)
REQUEST_TIMEOUT_SECONDS = 60


def send_request(
    method: str,
    url: str,
    *,
    body: bytes | None = None,
    content_type: str = "",
    read_response: Callable[[http.client.HTTPResponse], None] | None = None,
) -> bytes:
    """Send it and return the answer's body. ``read_response`` takes the body instead, for
    one too big for the memory. It is called once for each try, so it starts over.

    Raises ``urllib.error.HTTPError`` at once for an answer that asking again will not
    change (4xx), and the last error when every try has failed.
    """
    headers = {"Content-Type": content_type} if content_type else {}
    for seconds_to_wait in (*SECONDS_BEFORE_EACH_RETRY, None):
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                if read_response is None:
                    return bytes(response.read())
                read_response(response)
                return b""
        # OSError covers a refused or lost connection, a timeout, and urllib's own errors.
        except (OSError, http.client.HTTPException) as error:
            if seconds_to_wait is None or is_final_answer(error):
                raise
            logger.warning("%s %s failed (%s). Trying again in %s s.", method, url, error, seconds_to_wait)
            time.sleep(seconds_to_wait)
    raise AssertionError("unreachable: the last try returns or raises")


def is_final_answer(error: Exception) -> bool:
    """A 4xx answer, except 429: that one means "later"."""
    return isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429
