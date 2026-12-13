"""Browser URLs of stored media files.

A file field holds a name ("mushafs/<id>/lines/page-0007/line-03.png"), and the
storage turns that name into the URL a browser loads.

A file saved over under the same name (a re-exported line, a re-captured
template) keeps the same URL, and a browser may go on showing the copy it kept
from before. The URLs of those files carry a version, the time their row last
changed, so each save gives a new URL.
"""

from datetime import datetime

from django.core.files.storage import default_storage


def build_media_url(name: str | None) -> str | None:
    """The URL of a stored file, or None when the field holds no file."""
    if not name:
        return None
    return default_storage.url(name)


def build_versioned_media_url(name: str | None, changed_at: datetime) -> str | None:
    """``build_media_url`` with ``?v=`` and ``changed_at`` in milliseconds."""
    url = build_media_url(name)
    if url is None:
        return None
    return f"{url}?v={int(changed_at.timestamp() * 1000)}"
