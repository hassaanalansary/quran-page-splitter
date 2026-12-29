"""The app's files when they are not on this machine (``services.files``)."""

import os
import threading
import time
import uuid
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings

from api.models import Line, Page, Template
from api.services import cloning
from api.services import mushaf as mushaf_service
from api.services.export import build_lines_zip_of_page
from api.services.exports.export_page import export_lines
from api.services.files import local_copies
from api.services.files.local_copies import (
    delete_unused_copies,
    fetch_local_copies,
    get_local_path,
    keep_local_copy,
)
from api.services.files.stored_files import get_file_storage, read_stored_files, save_stored_file, save_stored_files
from api.tests.fake_remote_storage import FAKE_BUCKET_URL, FakeRemoteStorage, RemoteFilesMixin
from api.tests.helpers import MediaTestCase, bare_mushaf, make_pdf_bytes, make_png_bytes


class DiskFilesTests(MediaTestCase):
    def test_a_file_in_the_media_folder_is_its_own_local_copy(self):
        save_stored_file("pdfs/a.pdf", b"pdf")
        self.assertEqual(get_local_path("pdfs/a.pdf"), Path(get_file_storage().path("pdfs/a.pdf")))
        with self.assertRaises(FileNotFoundError):
            get_local_path("pdfs/b.pdf")

    def test_files_are_listed_with_their_subfolders(self):
        save_stored_files([("m/1/a.png", b"1"), ("m/1/lines/b.png", b"22"), ("m/2/c.png", b"3")])
        found = sorted((stored.name, stored.size) for stored in get_file_storage().list_files("m/1"))
        self.assertEqual(found, [("m/1/a.png", 1), ("m/1/lines/b.png", 2)])

    def test_deleting_files_leaves_no_empty_folder(self):
        save_stored_files([("gone/1/a.png", b"1"), ("gone/1/lines/b.png", b"2")])
        get_file_storage().delete_files(["gone/1/a.png", "gone/1/lines/b.png", "gone/1/never-was.png"])
        root = Path(get_file_storage().path(""))
        self.assertFalse((root / "gone").exists())
        self.assertTrue(root.exists())


class RemoteFilesTests(RemoteFilesMixin, SimpleTestCase):
    def test_many_files_are_read_in_their_order_on_several_threads(self):
        # Enough at once that one thread cannot serve them all.
        everyone_is_here = threading.Barrier(4, timeout=10)
        files = {f"{number}.png": str(number).encode() for number in range(100)}
        save_stored_files(files.items())
        read = FakeRemoteStorage.read_or_raise

        def read_together(storage, name):
            if name in ("0.png", "1.png", "2.png", "3.png"):
                everyone_is_here.wait()
            return read(storage, name)

        with mock.patch.object(FakeRemoteStorage, "read_or_raise", read_together):
            self.assertEqual(list(read_stored_files([*files, "gone.png"])), [*files.values(), None])

    def test_a_file_is_copied_here_once(self):
        save_stored_file("pdfs/a.pdf", b"pdf")
        path = get_local_path("pdfs/a.pdf")
        self.assertEqual((path, path.read_bytes()), (self.local_copies / "pdfs/a.pdf", b"pdf"))
        with mock.patch.object(FakeRemoteStorage, "download_file", side_effect=AssertionError("downloaded again")):
            self.assertEqual(get_local_path("pdfs/a.pdf"), path)

    def test_a_missing_file_leaves_nothing_behind(self):
        with self.assertRaises(FileNotFoundError):
            get_local_path("pdfs/gone.pdf")
        self.assertEqual([path for path in self.local_copies.rglob("*") if path.is_file()], [])

    def test_a_name_cannot_leave_the_folder(self):
        with self.assertRaises(Exception):  # noqa: B017  -- Django's SuspiciousFileOperation
            get_local_path("../settings.py")

    def test_many_copies_are_fetched_and_missing_ones_skipped(self):
        save_stored_files([("s/1.png", b"1"), ("s/2.png", b"2")])
        fetch_local_copies(["s/1.png", "s/gone.png", "s/2.png"])
        self.assertEqual(sorted(path.name for path in (self.local_copies / "s").iterdir()), ["1.png", "2.png"])

    def test_copies_nothing_reads_are_deleted_after_a_week(self):
        for name in ("old/a.png", "old/b.png", "new/c.png"):
            keep_local_copy(name, b"png")
        long_ago = time.time() - 8 * local_copies.SECONDS_PER_DAY
        for name in ("old/a.png", "old/b.png"):
            os.utime(self.local_copies / name, (long_ago, long_ago))
        # Reading a copy counts as using it.
        get_local_path("old/b.png")
        with override_settings(LOCAL_COPY_DAYS=7):
            self.assertEqual(delete_unused_copies(), 1)
        kept = sorted(path.name for path in self.local_copies.rglob("*.png"))
        self.assertEqual(kept, ["b.png", "c.png"])


class MushafWithRemoteFilesTests(RemoteFilesMixin, TestCase):
    """The mushaf's own life with its files in R2: made, exported, copied, deleted."""

    def setUp(self):
        super().setUp()
        self.mushaf = bare_mushaf("Remote")
        self.mushaf.pdf_page_count = 2
        self.mushaf.last_quran_pdf_page = 2
        self.mushaf.pdf_file.save(f"{uuid.uuid4().hex}.pdf", ContentFile(make_pdf_bytes(2)), save=True)
        self.page = Page.objects.create(mushaf=self.mushaf, page_number=1)
        self.line = Line.objects.create(page=self.page, line_number=1, bbox_x=0, bbox_y=0, bbox_w=300, bbox_h=80)
        template = Template(mushaf=self.mushaf, type="aya_separator")
        template.image.save("aya_separator.png", ContentFile(make_png_bytes()), save=True)

    @property
    def names(self) -> set[str]:
        return {stored.name for stored in get_file_storage().list_files()}

    def test_a_page_is_exported_and_downloaded(self):
        result = export_lines(user=self.mushaf.owner, mushaf_id=self.mushaf.pk, page_number=1)
        self.assertTrue(result["lines"][0]["line_png"].startswith(f"{FAKE_BUCKET_URL}/mushafs/{self.mushaf.pk}/lines/"))
        _, buffer = build_lines_zip_of_page(user=self.mushaf.owner, mushaf_id=self.mushaf.pk, page_number=1)
        buffer.close()

    def test_a_cover_is_drawn_and_its_url_versioned(self):
        detail = mushaf_service.regenerate_thumbnail(self.mushaf.pk, user=self.mushaf.owner)
        self.assertRegex(detail["thumbnail_url"], rf"^{FAKE_BUCKET_URL}/mushafs/.*/thumbnail\.png\?v=\d+$")

    def test_deleting_a_mushaf_deletes_its_files(self):
        export_lines(user=self.mushaf.owner, mushaf_id=self.mushaf.pk, page_number=1)
        mushaf_service.regenerate_thumbnail(self.mushaf.pk, user=self.mushaf.owner)
        self.assertEqual(len(self.names), 4)
        mushaf_service.delete_mushaf(self.mushaf.pk, user=self.mushaf.owner)
        self.assertEqual(self.names, set())

    def test_a_duplicate_keeps_what_it_shares(self):
        pdf_name = self.mushaf.pdf_file.name
        copy = cloning.duplicate(self.mushaf, owner=self.mushaf.owner)
        mushaf_service.delete_mushaf(self.mushaf.pk, user=self.mushaf.owner)
        template = copy.templates.get().image.name
        self.assertEqual(self.names, {pdf_name, template})
        mushaf_service.delete_mushaf(copy.pk, user=self.mushaf.owner)
        self.assertEqual(self.names, set())
