"""A stand-in for R2 in the tests: a storage whose files are not on this machine.

It has no ``path``, as R2 has none, so code that still counts on the media folder fails
here the way it would fail in production.
"""

from __future__ import annotations

import hashlib
import tempfile
import threading
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from django.core.files.base import ContentFile, File
from django.core.files.storage import Storage
from django.test import override_settings

from config.storages.file_storage import StoredFile

FAKE_BUCKET_URL = "https://files.example.test"


class FakeRemoteStorage(Storage):
    is_remote = True

    def __init__(self) -> None:
        self.contents: dict[str, bytes] = {}
        self.changed_at: dict[str, datetime] = {}
        #: The uploads that browsers are sending: upload id to part number to bytes.
        self.uploads: dict[str, dict[int, bytes]] = {}
        #: The threads that saved or read a file.
        self.threads: set[str] = set()

    def get_available_name(self, name: str, max_length: int | None = None) -> str:
        return name  # saving replaces

    def _save(self, name: str, content: File) -> str:
        self.threads.add(threading.current_thread().name)
        content.seek(0)
        self.contents[name] = content.read()
        self.changed_at[name] = datetime.now(UTC)
        return name

    def _open(self, name: str, mode: str = "rb") -> File:
        self.threads.add(threading.current_thread().name)
        return ContentFile(self.read_or_raise(name), name=name)

    def read_or_raise(self, name: str) -> bytes:
        try:
            return self.contents[name]
        except KeyError:
            raise FileNotFoundError(name) from None

    def exists(self, name: str) -> bool:
        return name in self.contents

    def delete(self, name: str) -> None:
        self.contents.pop(name, None)

    def size(self, name: str) -> int:
        return len(self.read_or_raise(name))

    def url(self, name: str | None) -> str:
        return f"{FAKE_BUCKET_URL}/{name}"

    def list_files(self, folder: str = "") -> Iterator[StoredFile]:
        prefix = f"{folder}/" if folder else ""
        for name in sorted(self.contents):
            if name.startswith(prefix):
                data = self.contents[name]
                yield StoredFile(name, len(data), self.changed_at[name], hashlib.md5(data).hexdigest())

    def delete_files(self, names: Iterable[str]) -> None:
        for name in names:
            self.delete(name)

    def download_file(self, name: str, path: Path) -> None:
        path.write_bytes(self.read_or_raise(name))

    # --- config.storages.r2_multipart --------------------------------------
    def start_upload(self, name: str) -> str:
        upload_id = f"upload-{len(self.uploads) + 1}"
        self.uploads[upload_id] = {}
        return upload_id

    def list_uploaded_parts(self, name: str, upload_id: str) -> dict[int, int] | None:
        parts = self.uploads.get(upload_id)
        return None if parts is None else {number: len(data) for number, data in sorted(parts.items())}

    def sign_part(self, name: str, upload_id: str, part_number: int, *, seconds: int) -> str:
        return f"{FAKE_BUCKET_URL}/{name}?uploadId={upload_id}&partNumber={part_number}"

    def finish_upload(self, name: str, upload_id: str) -> None:
        parts = self.uploads.pop(upload_id)
        self.save(name, ContentFile(b"".join(parts[number] for number in sorted(parts))))

    def give_up_upload(self, name: str, upload_id: str) -> None:
        self.uploads.pop(upload_id, None)

    def receive_part(self, url: str, data: bytes) -> None:
        """What the bucket does when a browser sends a part to its link."""
        query = parse_qs(urlsplit(url).query)
        self.uploads[query["uploadId"][0]][int(query["partNumber"][0])] = data


class RemoteFilesMixin:
    """Every file of these tests is in a ``FakeRemoteStorage``, one for each test."""

    def setUp(self) -> None:
        local_copies = tempfile.TemporaryDirectory()
        self.addCleanup(local_copies.cleanup)  # type: ignore[attr-defined]
        self.local_copies = Path(local_copies.name)
        backend = {"BACKEND": "api.tests.fake_remote_storage.FakeRemoteStorage"}
        override = override_settings(
            STORAGES={"default": backend, "exports": backend, "staticfiles": backend},
            LOCAL_COPIES_DIR=self.local_copies,
        )
        override.enable()
        self.addCleanup(override.disable)  # type: ignore[attr-defined]
        super().setUp()  # type: ignore[misc]
