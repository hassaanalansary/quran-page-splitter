"""Many files of the storage at once.

In R2 a file is a request of some 50 ms, whatever its size. The fifteen line images of a
page would take a second one after another, and the 18,000 word snapshots of a mushaf a
quarter of an hour. So the requests go side by side, on threads. On the disk there is
nothing to gain by that, and the files go one after another.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from typing import cast

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models.fields.files import FieldFile

from config.storages.file_storage import FileStorage, MultipartStorage

REQUESTS_AT_ONCE = 16
#: How many files may wait in memory for the code that uses them.
FILES_PER_BATCH = 64


def get_file_storage() -> FileStorage:
    """The storage of every file but the export copies."""
    return cast(FileStorage, default_storage)


def get_multipart_storage() -> MultipartStorage:
    """The same storage, where browsers can send it files themselves: only when
    ``UPLOAD_PDFS_STRAIGHT_TO_R2`` is on."""
    return cast(MultipartStorage, default_storage)


def do_for_each_file[Item, Result](work: Callable[[Item], Result], items: Iterable[Item]) -> Iterator[Result]:
    """``work`` of every item, in the items' order. ``work`` runs on several threads when
    the storage is remote, so it must not touch the database."""
    if not get_file_storage().is_remote:
        yield from map(work, items)
        return
    with ThreadPoolExecutor(REQUESTS_AT_ONCE) as threads:
        for batch in batched(items, FILES_PER_BATCH, strict=False):
            yield from threads.map(work, batch)


def read_stored_file(name: str | None) -> bytes | None:
    """None for a file that is not there, and for a file field that is empty."""
    if not name:
        return None
    try:
        with get_file_storage().open(name, "rb") as stored:
            return bytes(stored.read())
    except FileNotFoundError:
        return None


def read_stored_files(names: Iterable[str | None]) -> Iterator[bytes | None]:
    """The bytes of each file, in the order of ``names``."""
    return do_for_each_file(read_stored_file, names)


def save_stored_file(name: str, data: bytes) -> None:
    get_file_storage().save(name, ContentFile(data))


def save_stored_files(files: Iterable[tuple[str, bytes]]) -> None:
    """Save each ``(name, bytes)``. When it returns, every one of them can be read."""
    for _ in do_for_each_file(lambda file: save_stored_file(*file), files):
        pass


def name_file_of_field(field_file: FieldFile, filename: str) -> str:
    """Set a row's file field to the name that ``field_file.save(filename, …)`` would give
    it, and return the name. The file itself is saved apart, with others; so is the row."""
    name = str(field_file.field.generate_filename(field_file.instance, filename))
    setattr(field_file.instance, field_file.field.attname, name)
    return name
