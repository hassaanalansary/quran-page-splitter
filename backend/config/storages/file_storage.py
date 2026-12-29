"""What the app asks of its storage, whichever it is."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Any, Protocol


@dataclass(frozen=True)
class StoredFile:
    """One file of a listing."""

    name: str
    size: int
    changed_at: datetime
    #: Empty where the listing does not say it.
    md5: str = ""


class FileStorage(Protocol):
    """Django's storage methods that the app uses, and four things of our own."""

    #: Whether each file is a request over the network. Code that reads many small files
    #: then sends its requests side by side (``api.services.files.stored_files``).
    is_remote: bool

    def list_files(self, folder: str = "") -> Iterator[StoredFile]:
        """Every file under ``folder``, in its subfolders too. All files, without one."""

    def delete_files(self, names: Iterable[str]) -> None:
        """Delete many files. One that is not there is no error."""

    def download_file(self, name: str, path: Path) -> None:
        """Write a stored file to ``path``. Raises ``FileNotFoundError``."""

    # Django's own.
    def open(self, name: str, mode: str = "rb") -> IO[Any]: ...
    def save(self, name: str | None, content: Any, max_length: int | None = None) -> str: ...
    def exists(self, name: str) -> bool: ...
    def delete(self, name: str) -> None: ...
    def path(self, name: str) -> str: ...
    def size(self, name: str) -> int: ...
    def url(self, name: str | None) -> str: ...


class MultipartStorage(FileStorage, Protocol):
    """A storage that browsers send files to themselves (``config.storages.r2_multipart``)."""

    def start_upload(self, name: str) -> str: ...
    def list_uploaded_parts(self, name: str, upload_id: str) -> dict[int, int] | None: ...
    def sign_part(self, name: str, upload_id: str, part_number: int, *, seconds: int) -> str: ...
    def finish_upload(self, name: str, upload_id: str) -> None: ...
    def give_up_upload(self, name: str, upload_id: str) -> None: ...
