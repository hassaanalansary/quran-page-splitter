"""Copy the files from one storage to the other, when the app moves between the media
folder and R2 (``manage.py copy_files``).

It may run while the app works, and may run again: a file whose copy is there already is
passed over. Nothing is ever deleted, on either side.

Two kinds of files stay out of it. Page images are drawn anew where they are missing
(``manage.py draw_page_images``), and export copies have a storage of their own.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path

from api.services.files.local_copies import write_whole_file
from config.storages.file_storage import FileStorage, StoredFile

logger = logging.getLogger(__name__)

FILES_AT_ONCE = 16
#: A bigger file is copied on its own: boto3 already sends its parts side by side, and
#: each part is held in memory.
SMALL_FILE_BYTES = 8 * 1024 * 1024


def list_files_to_copy(source: FileStorage, target: FileStorage) -> list[StoredFile]:
    """The files of ``source`` that ``target`` lacks, or has only an older version of."""
    there = {file.name: file for file in target.list_files()}
    return [
        file
        for file in source.list_files()
        if belongs_to_the_copy(file.name) and not is_up_to_date(file, there.get(file.name), source, target)
    ]


def belongs_to_the_copy(name: str) -> bool:
    folders = name.split("/")[:-1]
    return folders[:1] != ["pages"] and folders[2:3] != ["exports"]


def is_up_to_date(file: StoredFile, copy: StoredFile | None, source: FileStorage, target: FileStorage) -> bool:
    if copy is None:
        return False
    if copy.changed_at >= file.changed_at:
        return True
    # Changed later, or only written later: every file of the bucket is newer than the one
    # on the disk that it was copied from. The contents tell the two apart.
    if copy.size != file.size:
        return False
    if file.name.startswith("pdfs/"):  # named after its content
        return True
    return find_md5(file, source) == find_md5(copy, target) != ""


def find_md5(file: StoredFile, storage: FileStorage) -> str:
    """Empty when it is not known without downloading the file."""
    if storage.is_remote:
        return file.md5
    with storage.open(file.name, "rb") as content:
        return hashlib.md5(content.read(), usedforsecurity=False).hexdigest()


def copy_files(files: list[StoredFile], source: FileStorage, target: FileStorage) -> Iterator[tuple[StoredFile, bool]]:
    """Copy each file, and say whether it worked."""

    def copy_one(file: StoredFile) -> tuple[StoredFile, bool]:
        return file, try_to_copy_file(file.name, source, target)

    yield from map(copy_one, (file for file in files if file.size > SMALL_FILE_BYTES))
    small_files = [file for file in files if file.size <= SMALL_FILE_BYTES]
    with ThreadPoolExecutor(FILES_AT_ONCE) as threads:
        for batch in batched(small_files, 500, strict=False):
            yield from threads.map(copy_one, batch)


def try_to_copy_file(name: str, source: FileStorage, target: FileStorage) -> bool:
    try:
        copy_file(name, source, target)
    except FileNotFoundError:
        logger.info("%s was deleted meanwhile", name)
    except Exception:
        logger.exception("Copying %s failed", name)
        return False
    return True


def copy_file(name: str, source: FileStorage, target: FileStorage) -> None:
    if target.is_remote:
        with source.open(name, "rb") as content:
            target.save(name, content)
    else:
        write_whole_file(Path(target.path(name)), lambda unfinished: source.download_file(name, unfinished))
