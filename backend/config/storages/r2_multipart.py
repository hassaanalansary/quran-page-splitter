"""Uploads that a browser sends straight to the bucket, in parts.

The browser has no keys for the bucket. For each part it gets a signed link: permission to
send that one part, for an hour. The parts are not a file yet, and no link can make them
one. The server does that, when all of them are there (``finish_upload``).

R2 deletes the parts of an upload that was never finished after 7 days, by a rule every new
bucket has.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from botocore.exceptions import ClientError


class MultipartUploads:
    """The methods of ``R2Storage`` for these uploads. The storage itself brings these:"""

    bucket_name: str
    get_object_parameters: Callable[[str], dict[str, Any]]

    @property
    def client(self) -> Any:
        raise NotImplementedError

    def start_upload(self, name: str) -> str:
        """The new upload's id, which every other method asks for."""
        answer = self.client.create_multipart_upload(
            Bucket=self.bucket_name, Key=name, ContentType="application/pdf", **self.get_object_parameters(name)
        )
        return str(answer["UploadId"])

    def list_uploaded_parts(self, name: str, upload_id: str) -> dict[int, int] | None:
        """The size of each part that has arrived, by its number. None when the bucket
        doesn't know the upload: it was finished, given up, or is over 7 days old."""
        try:
            return {part["PartNumber"]: part["Size"] for part in self.read_parts(name, upload_id)}
        except ClientError as error:
            if is_upload_unknown(error):
                return None
            raise

    def sign_part(self, name: str, upload_id: str, part_number: int, *, seconds: int) -> str:
        """The link that takes one part, by ``PUT``. Made here, without asking the bucket."""
        parameters = {"Bucket": self.bucket_name, "Key": name, "UploadId": upload_id, "PartNumber": part_number}
        return str(self.client.generate_presigned_url("upload_part", Params=parameters, ExpiresIn=seconds))

    def finish_upload(self, name: str, upload_id: str) -> None:
        """Make the parts that have arrived into the file."""
        parts = [{"PartNumber": part["PartNumber"], "ETag": part["ETag"]} for part in self.read_parts(name, upload_id)]
        self.client.complete_multipart_upload(
            Bucket=self.bucket_name, Key=name, UploadId=upload_id, MultipartUpload={"Parts": parts}
        )

    def give_up_upload(self, name: str, upload_id: str) -> None:
        """Delete the parts that have arrived."""
        try:
            self.client.abort_multipart_upload(Bucket=self.bucket_name, Key=name, UploadId=upload_id)
        except ClientError as error:
            if not is_upload_unknown(error):
                raise

    def read_parts(self, name: str, upload_id: str) -> list[dict[str, Any]]:
        pages = self.client.get_paginator("list_parts").paginate(Bucket=self.bucket_name, Key=name, UploadId=upload_id)
        return [part for page in pages for part in page.get("Parts", ())]


def is_upload_unknown(error: ClientError) -> bool:
    return bool(error.response["Error"]["Code"] == "NoSuchUpload")
