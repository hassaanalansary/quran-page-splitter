"""A path on this machine for a stored file.

MuPDF opens a PDF by its path, and a word snapshot is read again and again while a page is
worked on. When the files are in the media folder, that is the path. When they are in R2,
the file is copied here the first time it is needed::

    get_local_path("pdfs/3f2a….pdf")
        on the disk    media/pdfs/3f2a….pdf
        in R2          local_copies/pdfs/3f2a….pdf   downloaded once, then read from here

Only for files that never change under their name: a PDF is named after its content, and a
snapshot is never measured twice. A copy is therefore never out of date, and losing one
costs nothing but the next download.

A copy that nothing has read for ``LOCAL_COPY_DAYS`` is deleted. The web process and the
Celery worker share the folder.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path

from django.conf import settings
from django.utils._os import safe_join

from api.services.files.stored_files import do_for_each_file, get_file_storage

logger = logging.getLogger(__name__)

SECONDS_PER_DAY = 24 * 60 * 60
SECONDS_BETWEEN_CLEANUPS = 60 * 60


class LastCleanup:
    """When this process last looked for unused copies."""

    at = 0.0


def get_local_path(name: str | None) -> Path:
    """Raises ``FileNotFoundError`` when the file is not in the storage either, and for a
    file field that is empty."""
    if not name:
        raise FileNotFoundError("The file field is empty")
    storage = get_file_storage()
    if not storage.is_remote:
        path = Path(storage.path(name))
        if not path.is_file():
            raise FileNotFoundError(f"Not in the media folder: {name}")
        return path
    copy = locate_local_copy(name)
    if not mark_copy_as_used(copy):
        write_whole_file(copy, lambda unfinished: storage.download_file(name, unfinished))
        delete_unused_copies_now_and_then()
    return copy


def fetch_local_copies(names: Iterable[str | None]) -> None:
    """Have many files here before they are read one by one. One that is not in the storage
    is left out: reading it then says so."""
    if get_file_storage().is_remote:
        for _ in do_for_each_file(fetch_local_copy, names):
            pass


def fetch_local_copy(name: str | None) -> None:
    try:
        get_local_path(name)
    except FileNotFoundError:
        logger.debug("Nothing to copy: %s is not in the storage", name)


def keep_local_copy(name: str | None, data: bytes) -> None:
    """Keep a file that was just saved to the storage, because it is read next."""
    if name and get_file_storage().is_remote:
        write_whole_file(locate_local_copy(name), lambda unfinished: unfinished.write_bytes(data))


def forget_local_copy(name: str) -> None:
    """For a file that turned out not to be what its name says."""
    if get_file_storage().is_remote:
        locate_local_copy(name).unlink(missing_ok=True)


def locate_local_copy(name: str) -> Path:
    return Path(safe_join(settings.LOCAL_COPIES_DIR, name))


def mark_copy_as_used(copy: Path) -> bool:
    """False when there is no copy. The time a file was last read is not something every
    disk keeps, so the time it was changed says it here."""
    try:
        os.utime(copy)
    except FileNotFoundError:
        return False
    return True


def write_whole_file(path: Path, write: Callable[[Path], object]) -> None:
    """``write`` fills a file of another name, which then takes the place of ``path``: a
    reader never sees half a file, and two processes never mix theirs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        write(unfinished)
        os.replace(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)


def delete_unused_copies_now_and_then() -> None:
    """At most once an hour, and only after a download: that is when the folder grows."""
    now = time.monotonic()
    if LastCleanup.at and now - LastCleanup.at < SECONDS_BETWEEN_CLEANUPS:
        return
    LastCleanup.at = now
    delete_unused_copies()


def delete_unused_copies() -> int:
    """Delete the copies nothing has read for ``LOCAL_COPY_DAYS``. Returns how many."""
    root = Path(settings.LOCAL_COPIES_DIR)
    now = time.time()
    oldest_kept = now - settings.LOCAL_COPY_DAYS * SECONDS_PER_DAY
    deleted = 0
    for parent, _folders, filenames in os.walk(root, topdown=False):
        # A folder made a moment ago is empty because its first file is on its way.
        is_folder_new = Path(parent).stat().st_mtime > now - SECONDS_BETWEEN_CLEANUPS
        for filename in filenames:
            copy = Path(parent) / filename
            try:
                if copy.stat().st_mtime < oldest_kept:
                    copy.unlink()
                    deleted += 1
            except FileNotFoundError:  # the other process was faster
                continue
        if Path(parent) != root and not is_folder_new:
            try:
                os.rmdir(parent)
            except OSError:  # not empty
                continue
    if deleted:
        logger.info("Deleted %d local copies unused for %d days", deleted, settings.LOCAL_COPY_DAYS)
    return deleted
