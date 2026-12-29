"""PDFs that the browser sends straight to the storage (api.services.pdf_uploads)."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import cast
from unittest import mock

import fitz  # PyMuPDF
from django.test import override_settings
from django.utils import timezone

from api.models import Mushaf, SourcePdf
from api.services.files.stored_files import get_file_storage
from api.services.pdf_uploads import start_upload
from api.services.pdf_uploads.start_upload import measure_parts
from api.tests.fake_remote_storage import FakeRemoteStorage, RemoteFilesMixin
from api.tests.helpers import ApiTestCase, bare_mushaf, make_pdf_bytes, make_png_bytes, make_user

PART_BYTES = 400


def make_locked_pdf() -> bytes:
    with fitz.open(stream=make_pdf_bytes(1), filetype="pdf") as document:
        return bytes(document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret"))


class PdfUploadTestCase(RemoteFilesMixin, ApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        parts = mock.patch.object(start_upload, "PART_BYTES", PART_BYTES)
        parts.start()
        self.addCleanup(parts.stop)
        self.pdf = make_pdf_bytes(3)
        self.sha = hashlib.sha256(self.pdf).hexdigest()

    @property
    def bucket(self) -> FakeRemoteStorage:
        return cast(FakeRemoteStorage, get_file_storage())

    def start(self, data: bytes | None = None, *, name: str = "M", sha: str | None = None):
        data = data or self.pdf
        body = {"sha256": sha or hashlib.sha256(data).hexdigest(), "size_bytes": len(data), "mushaf_name": name}
        return self.client.post("/api/pdf-uploads", body, content_type="application/json")

    def send_parts(self, part_urls: dict[str, str], data: bytes | None = None) -> None:
        data = data or self.pdf
        for number, url in part_urls.items():
            start = (int(number) - 1) * PART_BYTES
            self.bucket.receive_part(url, data[start : start + PART_BYTES])

    def create(self, sha: str | None = None, *, name: str = "M"):
        body = {"name": name, "qiraa": None, "pdf_original_name": "scan.pdf"}
        return self.client.post(f"/api/pdf-uploads/{sha or self.sha}/mushaf", body, content_type="application/json")

    def upload(self, data: bytes, *, sha: str | None = None):
        sha = sha or hashlib.sha256(data).hexdigest()
        self.send_parts(self.start(data, sha=sha).json()["part_urls"], data)
        return self.create(sha)


@override_settings(UPLOAD_PDFS_STRAIGHT_TO_R2=True)
class UploadInPartsTests(PdfUploadTestCase):
    def test_from_the_first_question_to_the_mushaf(self):
        plan = self.start().json()
        self.assertEqual((plan["way"], plan["part_bytes"]), ("parts", PART_BYTES))
        self.assertEqual([int(number) for number in plan["part_urls"]], list(measure_parts(len(self.pdf))))
        self.send_parts(plan["part_urls"])

        response = self.create()

        self.assertEqual(response.status_code, 201, response.content)
        created = response.json()
        self.assertEqual(created["mushaf"]["pdf_page_count"], 3)
        self.assertFalse(created["warnings"]["duplicate_file"])
        mushaf = Mushaf.objects.get(pk=created["mushaf"]["id"])
        self.assertEqual((mushaf.pdf_file.name, mushaf.pdf_original_name), (f"pdfs/{self.sha}.pdf", "scan.pdf"))
        self.assertTrue(mushaf.thumbnail)
        self.assertEqual(self.bucket.contents[f"pdfs/{self.sha}.pdf"], self.pdf)
        source_pdf = SourcePdf.objects.get()
        self.assertEqual((source_pdf.page_count, source_pdf.upload_id), (3, ""))

    def test_an_interrupted_upload_goes_on_with_the_missing_parts(self):
        first = self.start().json()["part_urls"]
        self.send_parts({number: url for number, url in first.items() if number != "2"})
        self.assertEqual(self.create().status_code, 409)
        again = self.start().json()["part_urls"]
        self.assertEqual(again, {"2": first["2"]})
        self.send_parts(again)
        self.assertEqual(self.create().status_code, 201)

    def test_a_part_cut_short_is_asked_for_again(self):
        urls = self.start().json()["part_urls"]
        self.send_parts(urls)
        self.bucket.receive_part(urls["1"], b"short")
        self.assertEqual(self.create().status_code, 409)
        self.assertEqual(list(self.start().json()["part_urls"]), ["1"])

    def test_an_upload_the_bucket_forgot_starts_again(self):
        self.send_parts(self.start().json()["part_urls"])
        self.bucket.uploads.clear()
        self.assertEqual(self.create().status_code, 409)
        self.assertEqual(self.upload(self.pdf).status_code, 201)

    def test_a_pdf_that_was_joined_but_not_checked_is_not_sent_again(self):
        self.send_parts(self.start().json()["part_urls"])
        with (
            mock.patch("api.services.pdf_uploads.finish_upload.get_local_path", side_effect=RuntimeError("cut off")),
            self.assertRaises(RuntimeError),
        ):
            self.create()
        plan = self.start().json()
        self.assertEqual((plan["way"], plan["part_urls"]), ("parts", {}))
        self.assertEqual(self.create().status_code, 201)

    def test_nothing_was_uploaded(self):
        self.assertEqual(self.create().status_code, 409)

    def test_a_file_that_cannot_be_used_is_refused_and_deleted(self):
        for case, data, sha, message in (
            ("not what was announced", self.pdf, "a" * 64, "damaged"),
            ("not a PDF", b"hello " * 200, None, "not a readable PDF"),
            ("a picture", make_png_bytes((300, 300)), None, "not a readable PDF"),
            ("locked", make_locked_pdf(), None, "password"),
        ):
            with self.subTest(case):
                response = self.upload(data, sha=sha)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.json()["detail"])
                self.assertEqual(self.bucket.contents, {})
                self.assertFalse(SourcePdf.objects.exists())
                self.assertFalse(any(path.is_file() for path in self.local_copies.rglob("*")))

    def test_what_nobody_made_a_mushaf_of_is_deleted_after_a_day(self):
        self.start()
        finished = make_pdf_bytes(2)
        self.send_parts(self.start(finished).json()["part_urls"], finished)
        bare_mushaf("Taken", owner=self.user)
        self.assertEqual(self.create(hashlib.sha256(finished).hexdigest(), name="Taken").status_code, 409)
        self.assertEqual(SourcePdf.objects.count(), 2)

        SourcePdf.objects.update(updated_at=timezone.now() - timedelta(days=2))
        self.start(make_pdf_bytes(1))

        self.assertEqual(SourcePdf.objects.count(), 1)
        self.assertEqual(self.bucket.contents, {})
        self.assertEqual(len(self.bucket.uploads), 1)

    def test_a_pdf_with_a_mushaf_is_never_abandoned(self):
        self.upload(self.pdf)
        SourcePdf.objects.update(updated_at=timezone.now() - timedelta(days=9))
        self.start(make_pdf_bytes(1))
        self.assertIn(f"pdfs/{self.sha}.pdf", self.bucket.contents)


class PlanTests(PdfUploadTestCase):
    @override_settings(UPLOAD_PDFS_STRAIGHT_TO_R2=True)
    def test_a_pdf_that_is_here_is_not_sent_again(self):
        self.upload(self.pdf)
        self.client.force_login(make_user("other@example.com"))
        self.assertEqual(self.start().json()["way"], "stored")
        created = self.create().json()
        self.assertTrue(created["warnings"]["duplicate_file"])
        self.assertEqual(Mushaf.objects.filter(pdf_file=f"pdfs/{self.sha}.pdf").count(), 2)

    def test_through_the_form_when_that_is_the_way(self):
        self.assertEqual(self.start().json()["way"], "form")
        self.assertFalse(SourcePdf.objects.exists())

    def test_a_name_that_is_taken_is_refused_before_the_upload(self):
        bare_mushaf("Taken", owner=self.user)
        self.assertEqual(self.start(name="Taken").status_code, 409)

    @override_settings(MAX_PDF_MB=0)
    def test_a_pdf_that_is_too_big_is_refused(self):
        self.assertEqual(self.start().status_code, 400)

    def test_a_hash_must_be_a_hash(self):
        self.assertEqual(self.start(sha="../../secrets").status_code, 422)
        self.assertEqual(self.create("x").status_code, 422)

    def test_signing_in_is_needed(self):
        self.client.logout()
        self.assertEqual(self.start().status_code, 401)
        self.assertEqual(self.create().status_code, 401)

    def test_the_last_part_is_the_rest(self):
        self.assertEqual(measure_parts(2 * PART_BYTES), {1: PART_BYTES, 2: PART_BYTES})
        self.assertEqual(measure_parts(PART_BYTES + 1), {1: PART_BYTES, 2: 1})
