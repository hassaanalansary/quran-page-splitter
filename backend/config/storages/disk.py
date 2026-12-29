"""The media folder of this machine."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path

from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible

from config.storages.file_storage import StoredFile


@deconstructible(path="config.storages.disk.DiskStorage")
class DiskStorage(FileSystemStorage):
    is_remote = False

    def list_files(self, folder: str = "") -> Iterator[StoredFile]:
        root = Path(self.location)
        for parent, _folders, filenames in os.walk(self.path(folder) if folder else root):
            for filename in filenames:
                path = Path(parent) / filename
                facts = path.stat()
                yield StoredFile(
                    path.relative_to(root).as_posix(), facts.st_size, datetime.fromtimestamp(facts.st_mtime, UTC)
                )

    def delete_files(self, names: Iterable[str]) -> None:
        folders = set()
        for name in names:
            path = Path(self.path(name))
            path.unlink(missing_ok=True)
            folders.add(path.parent)
        for folder in folders:
            self.remove_empty_folders(folder)

    def remove_empty_folders(self, folder: Path) -> None:
        """``folder`` and the ones above it, up to the media folder, as long as each is
        empty. R2 has no folders, so there is nothing like it there."""
        root = Path(self.location)
        while root in folder.parents:
            try:
                folder.rmdir()
            except OSError:  # not empty, or gone already
                return
            folder = folder.parent

    def download_file(self, name: str, path: Path) -> None:
        shutil.copyfile(self.path(name), path)
