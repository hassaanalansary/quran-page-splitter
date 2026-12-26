"""The default file storage of a job's container: its own disk, backed by the server's.

::

    read   on this disk?  use it.  missing?  download it from the server, keep it, use it
    write  this disk first, then send it to the server

Every place that reads ``field.path`` keeps working, because the file really is local.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.core.files.base import File
from django.core.files.storage import FileSystemStorage, Storage

from api.services.job_files.download import download_media_file
from api.services.job_files.upload import upload_job_file


class DropletBackedStorage(Storage):
    """Takes the options of ``FileSystemStorage``, which it uses for this machine's disk."""

    def __init__(self, **options: Any) -> None:
        self.own_disk = FileSystemStorage(**options)

    def path(self, name: str) -> str:
        """Where the file is on this machine, once it is there. ``FileNotFoundError`` when
        the server has no such file either."""
        path = self.own_disk.path(name)
        if not self.own_disk.exists(name):
            download_media_file(name, Path(path))
        return path

    def exists(self, name: str) -> bool:
        """Whether the file is here or on the server. A job asks right before it opens the
        file, so the answer comes with the file."""
        try:
            self.path(name)
        except FileNotFoundError:
            return False
        return True

    def size(self, name: str) -> int:
        return Path(self.path(name)).stat().st_size

    def url(self, name: str | None) -> str:
        return self.own_disk.url(name)

    def is_name_available(self, name: str, max_length: int | None = None) -> bool:
        return self.own_disk.is_name_available(name, max_length=max_length)

    def delete(self, name: str) -> None:
        """Delete this machine's copy only. The one file a job deletes is a line image under
        a name from an older media layout, and the server keeps that one."""
        self.own_disk.delete(name)

    def _open(self, name: str, mode: str = "rb") -> File:
        self.path(name)
        return self.own_disk.open(name, mode)

    def _save(self, name: str, content: File) -> str:
        saved_name = self.own_disk.save(name, content)
        upload_job_file(saved_name, Path(self.own_disk.path(saved_name)))
        return saved_name
