"""The R2 storage: which requests it sends, checked against boto3's own description of
them (``Stubber``). Nothing leaves the machine."""

import io
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from botocore.exceptions import IncompleteReadError
from botocore.response import StreamingBody
from botocore.stub import Stubber
from django.core.files.base import ContentFile
from django.test import SimpleTestCase

from config.storages.file_storage import StoredFile
from config.storages.r2 import R2Storage

BUCKET = "test-bucket"


def make_body(data: bytes, *, promised: int | None = None) -> StreamingBody:
    return StreamingBody(io.BytesIO(data), promised if promised is not None else len(data))


class R2StorageTests(SimpleTestCase):
    def setUp(self):
        self.storage = R2Storage(
            bucket_name=BUCKET,
            endpoint_url="https://account.r2.example.test",
            access_key="key",
            secret_key="secret",
            region_name="auto",
            custom_domain="files.example.test",
            querystring_auth=False,
            object_parameters={"CacheControl": "public, max-age=2592000, immutable"},
        )
        self.requests = Stubber(self.storage.client)
        self.requests.activate()
        self.addCleanup(self.requests.assert_no_pending_responses)

    def test_a_file_is_read_with_one_request(self):
        self.requests.add_response("get_object", {"Body": make_body(b"png")}, {"Bucket": BUCKET, "Key": "a/b.png"})
        with self.storage.open("a/b.png", "rb") as stored:
            self.assertEqual(stored.read(), b"png")

    def test_a_missing_file_is_the_error_the_disk_gives(self):
        self.requests.add_client_error("get_object", "NoSuchKey", http_status_code=404)
        with self.assertRaises(FileNotFoundError):
            self.storage.open("gone.png", "rb")

    def test_an_answer_that_broke_off_is_asked_for_again(self):
        self.requests.add_response("get_object", {"Body": make_body(b"pn", promised=3)})
        self.requests.add_response("get_object", {"Body": make_body(b"png")})
        with self.assertLogs("config.storages.r2", "WARNING"):
            self.assertEqual(self.storage.read_bytes("a.png"), b"png")

    def test_it_gives_up_after_three_broken_answers(self):
        for _ in range(3):
            self.requests.add_response("get_object", {"Body": make_body(b"pn", promised=3)})
        with self.assertLogs("config.storages.r2", "WARNING"), self.assertRaises(IncompleteReadError):
            self.storage.read_bytes("a.png")

    def test_a_folder_is_listed_with_its_subfolders(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        page = {"IsTruncated": True, "NextContinuationToken": "next"}
        first = {"Contents": [{"Key": "m/1.png", "Size": 3, "LastModified": now, "ETag": '"0f"'}], **page}
        second = {
            "Contents": [{"Key": "m/lines/2.png", "Size": 5, "LastModified": now, "ETag": '"0f-2"'}],
            "IsTruncated": False,
        }
        # The slash matters: without it "m" would also list "mushaf-2/...".
        self.requests.add_response("list_objects_v2", first, {"Bucket": BUCKET, "Prefix": "m/"})
        self.requests.add_response(
            "list_objects_v2", second, {"Bucket": BUCKET, "Prefix": "m/", "ContinuationToken": "next"}
        )
        self.assertEqual(
            list(self.storage.list_files("m")),
            [StoredFile("m/1.png", 3, now, "0f"), StoredFile("m/lines/2.png", 5, now, "")],
        )

    def test_files_are_deleted_a_thousand_to_a_request(self):
        names = [f"{number}.png" for number in range(1001)]
        for batch in (names[:1000], names[1000:]):
            objects = {"Objects": [{"Key": name} for name in batch], "Quiet": True}
            self.requests.add_response("delete_objects", {}, {"Bucket": BUCKET, "Delete": objects})
        self.storage.delete_files(names)

    def test_a_refused_batch_is_deleted_one_by_one(self):
        self.requests.add_client_error("delete_objects", "InvalidRequest", http_status_code=400)
        for name in ("a.png", "b.png"):
            self.requests.add_response("delete_object", {}, {"Bucket": BUCKET, "Key": name})
        with self.assertLogs("config.storages.r2", "WARNING"):
            self.storage.delete_files(["a.png", "b.png"])

    def test_a_saved_file_carries_how_long_it_may_be_kept(self):
        with mock.patch.object(self.storage.bucket.meta.client, "upload_fileobj") as upload:
            self.assertEqual(self.storage.save("a.png", ContentFile(b"png")), "a.png")
        extra = upload.call_args.kwargs.get("ExtraArgs") or upload.call_args.args[-1]
        self.assertEqual(extra["CacheControl"], "public, max-age=2592000, immutable")
        self.assertEqual(extra["ContentType"], "image/png")

    def test_a_download_of_a_missing_file(self):
        self.requests.add_client_error("head_object", "404", http_status_code=404)
        with TemporaryDirectory() as folder, self.assertRaises(FileNotFoundError):
            self.storage.download_file("gone.pdf", Path(folder) / "gone.pdf")

    def test_the_url_is_the_public_domain_and_never_expires(self):
        self.assertEqual(self.storage.url("pdfs/a.pdf"), "https://files.example.test/pdfs/a.pdf")
