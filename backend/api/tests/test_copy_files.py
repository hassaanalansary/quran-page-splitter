"""Moving the files between the media folder and R2 (api.services.files.copy_files)."""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import cast
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from api.tests.fake_remote_storage import FakeRemoteStorage
from api.tests.helpers import MediaTestCase
from config.storages.disk import DiskStorage

DISK = {"BACKEND": "config.storages.disk.DiskStorage", "OPTIONS": {"allow_overwrite": True}}
BUCKET = {"BACKEND": "api.tests.fake_remote_storage.FakeRemoteStorage"}

PDF = "pdfs/abc.pdf"
TEMPLATE = "mushafs/1/templates/sura_header.png"
LINE = "mushafs/1/lines/page-0001/line-01.png"
LONG_AGO = 1_000_000_000


@override_settings(STORAGES={"default": DISK, "disk": DISK, "r2": BUCKET, "exports": BUCKET, "staticfiles": DISK})
class CopyFilesTests(MediaTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.disk = cast(DiskStorage, storages["disk"])
        self.bucket = cast(FakeRemoteStorage, storages["r2"])
        # Both live as long as the class.
        self.bucket.contents.clear()
        self.disk.delete_files([file.name for file in self.disk.list_files()])
        for name in (PDF, TEMPLATE, LINE, "pages/abc/0001.png", "mushafs/1/exports/lines.zip"):
            self.write_on_disk(name, name.encode())

    def write_on_disk(self, name: str, data: bytes, *, changed_at: float = LONG_AGO) -> None:
        self.disk.save(name, ContentFile(data))
        os.utime(self.disk.path(name), (changed_at, changed_at))

    def read_from_disk(self, name: str) -> bytes:
        return Path(self.disk.path(name)).read_bytes()

    def copy(self, to: str, **options: bool) -> str:
        output = io.StringIO()
        call_command("copy_files", to=to, stdout=output, **options)
        return output.getvalue()

    def test_everything_but_page_images_and_exports_goes_to_the_bucket(self):
        self.assertIn("3 files to copy", self.copy("r2", dry_run=True))
        self.assertEqual(self.bucket.contents, {})
        self.copy("r2")
        self.assertEqual(self.bucket.contents, {name: name.encode() for name in (PDF, TEMPLATE, LINE)})
        self.assertTrue(self.disk.exists(LINE))

    def test_the_second_time_takes_what_changed_meanwhile(self):
        self.copy("r2")
        self.assertIn("0 files to copy", self.copy("r2"))
        self.write_on_disk(TEMPLATE, b"drawn again", changed_at=LONG_AGO * 3)
        self.write_on_disk("mushafs/2/thumbnail.png", b"new")
        self.assertIn("2 files to copy", self.copy("r2"))
        self.assertEqual(self.bucket.contents[TEMPLATE], b"drawn again")

    def test_a_file_replaced_in_the_bucket_is_not_put_back(self):
        self.copy("r2")
        self.bucket.save(TEMPLATE, ContentFile(b"newer"))
        self.assertIn("0 files to copy", self.copy("r2"))

    def test_the_way_back_takes_only_what_is_new_in_the_bucket(self):
        self.copy("r2")
        self.bucket.save(TEMPLATE, ContentFile(TEMPLATE.upper().encode()))  # of the same size
        self.bucket.save("mushafs/2/thumbnail.png", ContentFile(b"new"))
        self.bucket.save("pages/abc/0002.png", ContentFile(b"drawn there"))
        self.assertIn("2 files to copy", self.copy("disk"))
        self.assertEqual(self.read_from_disk(TEMPLATE), TEMPLATE.upper().encode())
        self.assertEqual(self.read_from_disk("mushafs/2/thumbnail.png"), b"new")
        self.assertFalse(self.disk.exists("pages/abc/0002.png"))

    def test_a_file_that_fails_does_not_stop_the_others(self):
        save = self.bucket._save

        def fail_for_the_template(name, content):
            if name == TEMPLATE:
                raise ConnectionError("broke off")
            return save(name, content)

        with (
            mock.patch.object(self.bucket, "_save", fail_for_the_template),
            self.assertLogs("api.services.files.copy_files", "ERROR"),
            self.assertRaisesMessage(CommandError, "1 files were not copied"),
        ):
            self.copy("r2")
        self.assertEqual(set(self.bucket.contents), {PDF, LINE})
        self.assertIn("1 files to copy", self.copy("r2"))


class WithoutABucketTests(SimpleTestCase):
    def test_it_says_what_is_missing(self):
        with self.assertRaisesMessage(CommandError, "R2_BUCKET_NAME"):
            call_command("copy_files", to="r2")
