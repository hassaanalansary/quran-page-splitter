"""The Cloudflare R2 bucket.

R2 speaks Amazon's S3 protocol, so django-storages' S3 storage does the work. Three things
are changed, all for speed: every use of the bucket is a request over the network.

* One connection serves the whole process. The parent makes one per thread, at about a
  tenth of a second of processor time each.
* A file opened to be read is one request. The parent sends three: does it exist, how big
  is it, and then the bytes.
* Many files are listed, and deleted, a thousand to a request.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from functools import cached_property
from itertools import batched
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError, HTTPClientError, IncompleteReadError
from django.core.files.base import ContentFile, File
from django.utils.deconstruct import deconstructible
from storages.backends.s3 import S3Storage  # type: ignore[import-untyped]

from config.storages.file_storage import StoredFile
from config.storages.r2_multipart import MultipartUploads

logger = logging.getLogger(__name__)

#: The most names one delete request takes.
FILES_PER_DELETE = 1000
#: The bytes of a file may stop halfway. boto3 repeats a request that failed, but not one
#: whose answer broke off.
READ_ATTEMPTS = 3


@deconstructible(path="config.storages.r2.R2Storage")
class R2Storage(MultipartUploads, S3Storage):
    is_remote = True

    @cached_property
    def connection(self) -> Any:
        return super().connection

    @property
    def client(self) -> Any:
        """boto3's client: one method per S3 operation, and safe to use from many threads."""
        return self.connection.meta.client

    def _open(self, name: str, mode: str = "rb") -> File:
        if mode != "rb":
            raise ValueError(f"A file of the bucket is opened to be read, not with mode {mode!r}")
        return ContentFile(self.read_bytes(name), name=name)

    def read_bytes(self, name: str) -> bytes:
        for attempt in range(1, READ_ATTEMPTS + 1):
            try:
                answer = self.client.get_object(Bucket=self.bucket_name, Key=self._normalize_name(name))
                return bytes(answer["Body"].read())
            except ClientError as error:
                raise_if_file_is_missing(error, name)
                raise
            except (HTTPClientError, IncompleteReadError):
                if attempt == READ_ATTEMPTS:
                    raise
                logger.warning("Reading %s from R2 broke off; trying again", name)
        raise AssertionError("unreachable")

    def list_files(self, folder: str = "") -> Iterator[StoredFile]:
        prefix = f"{folder.rstrip('/')}/" if folder else ""
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket_name, Prefix=prefix)
        for page in pages:
            for entry in page.get("Contents", ()):
                # The ETag of a file sent in parts is no MD5, and has a dash.
                etag = entry.get("ETag", "").strip('"')
                md5 = "" if "-" in etag else etag
                yield StoredFile(entry["Key"], entry["Size"], entry["LastModified"], md5)

    def delete_files(self, names: Iterable[str]) -> None:
        for batch in batched(names, FILES_PER_DELETE, strict=False):
            try:
                self.delete_batch(batch)
            except ClientError:
                # boto3 signs this one request with a checksum, and R2's documents do not
                # say which ones it takes there.
                logger.warning("R2 refused to delete %d files at once; going one by one", len(batch), exc_info=True)
                for name in batch:
                    self.delete(name)

    def delete_batch(self, names: tuple[str, ...]) -> None:
        answer = self.client.delete_objects(
            Bucket=self.bucket_name, Delete={"Objects": [{"Key": name} for name in names], "Quiet": True}
        )
        for error in answer.get("Errors", ()):
            logger.warning("R2 did not delete %s: %s", error.get("Key"), error.get("Message"))

    def download_file(self, name: str, path: Path) -> None:
        """In parts, several at once: this is for the big files."""
        try:
            self.client.download_file(self.bucket_name, self._normalize_name(name), str(path))
        except ClientError as error:
            raise_if_file_is_missing(error, name)
            raise


def raise_if_file_is_missing(error: ClientError, name: str) -> None:
    """Turn R2's 404 into the ``FileNotFoundError`` that the disk raises."""
    if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
        raise FileNotFoundError(f"Not in the bucket: {name}") from error
