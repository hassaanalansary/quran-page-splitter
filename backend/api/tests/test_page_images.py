"""The images of a PDF's pages, drawn once and kept (api.services.page_images)."""

from __future__ import annotations

import io
import uuid
from datetime import timedelta
from unittest import mock

import fitz  # PyMuPDF
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from api.models import Mushaf, Page, PdfPageImage, SourcePdf, VisibilityChoices
from api.services.files.stored_files import get_file_storage
from api.services.mushaf import create_mushaf, delete_mushaf
from api.services.page_images import drawing, open_images
from api.services.page_images.drawing import claim_drawing, draw_for_one_turn, draw_until_done
from api.services.page_images.kept_images import keep_image, list_drawn_pages
from api.services.page_images.open_images import load_page_image, open_page_images
from api.services.page_images.page_sizes import PageSizes
from api.services.page_images.source_pdfs import find_source_pdf_of_mushaf
from api.tasks import draw_pages_task
from api.tests.fake_remote_storage import FAKE_BUCKET_URL, RemoteFilesMixin
from api.tests.helpers import ApiTestCase, MediaTestCase, default_user, make_pdf_bytes, make_png_bytes, make_user
from core.pdf import render_page_from


def create_mushaf_of(pdf: bytes, name: str = "M", owner=None) -> Mushaf:
    created = create_mushaf(
        owner=owner or default_user(),
        pdf_file=SimpleUploadedFile("m.pdf", pdf, content_type="application/pdf"),
        name=name,
        qiraa=None,
        first_quran_pdf_page=1,
        last_quran_pdf_page=None,
    )
    return Mushaf.objects.get(pk=created["mushaf"]["id"])


def list_stored_images() -> list[str]:
    return sorted(stored.name.rsplit("/", 1)[1] for stored in get_file_storage().list_files("pages"))


@override_settings(KEEP_PAGE_IMAGES=True)
class OpenPageImagesTests(RemoteFilesMixin, MediaTestCase):
    def setUp(self):
        super().setUp()
        self.pdf = make_pdf_bytes(3)
        self.mushaf = create_mushaf_of(self.pdf)

    def test_a_page_is_drawn_once_for_every_mushaf_of_the_pdf(self):
        first = load_page_image(self.mushaf, 2)
        other = create_mushaf_of(self.pdf, name="Other", owner=make_user("other@example.com"))
        with mock.patch.object(open_images, "render_page_from", side_effect=AssertionError("drawn again")):
            self.assertEqual(load_page_image(other, 2), first)
        self.assertEqual(list_stored_images(), ["0002.png"])

    def test_the_pdf_is_not_opened_when_every_page_is_kept(self):
        load_page_image(self.mushaf, 1)
        with (
            mock.patch.object(open_images, "get_local_path", side_effect=AssertionError("PDF opened")),
            open_page_images(self.mushaf) as pages,
        ):
            self.assertTrue(pages.load(1).startswith(b"\x89PNG"))

    def test_an_image_whose_file_is_gone_is_drawn_again(self):
        image = load_page_image(self.mushaf, 1)
        get_file_storage().delete_files([stored.name for stored in get_file_storage().list_files("pages")])
        self.assertEqual(load_page_image(self.mushaf, 1), image)
        self.assertEqual(list_stored_images(), ["0001.png"])

    @override_settings(KEEP_PAGE_IMAGES=False)
    def test_nothing_is_kept_when_that_is_turned_off(self):
        self.assertTrue(load_page_image(self.mushaf, 1).startswith(b"\x89PNG"))
        self.assertEqual(list_stored_images(), [])
        self.assertFalse(PdfPageImage.objects.exists())

    def test_the_sizes_of_drawn_pages_come_from_their_rows(self):
        with Image.open(io.BytesIO(load_page_image(self.mushaf, 1))) as image:
            size = image.size
        sizes = PageSizes(self.mushaf)
        with mock.patch("api.services.page_images.page_sizes.page_sizes", return_value={2: (7, 9)}) as read:
            self.assertEqual(sizes.find(1), size)
            read.assert_not_called()
            self.assertEqual(sizes.find(2), (7, 9))
            self.assertIsNone(sizes.find(4))
            read.assert_called_once()


@override_settings(KEEP_PAGE_IMAGES=True)
class DrawingTests(RemoteFilesMixin, MediaTestCase):
    def setUp(self):
        super().setUp()
        self.mushaf = create_mushaf_of(make_pdf_bytes(3))
        self.source_pdf = find_source_pdf_of_mushaf(self.mushaf)

    def claim(self) -> uuid.UUID:
        drawing_id = claim_drawing(self.source_pdf)
        assert drawing_id is not None
        return drawing_id

    def test_draws_every_page_and_ends(self):
        draw_until_done(self.source_pdf.pk, self.claim())
        self.assertEqual(list_drawn_pages(self.source_pdf), [1, 2, 3])
        self.assertEqual(list_stored_images(), ["0001.png", "0002.png", "0003.png"])
        self.source_pdf.refresh_from_db()
        self.assertIsNotNone(self.source_pdf.drawing_ended_at)
        self.assertIsNone(claim_drawing(self.source_pdf))

    def test_only_one_of_two_callers_gets_to_draw(self):
        self.claim()
        self.assertIsNone(claim_drawing(self.source_pdf))

    def test_a_silent_drawing_is_replaced_and_stops_if_it_comes_back(self):
        old = self.claim()
        SourcePdf.objects.update(drawing_seen_at=timezone.now() - timedelta(minutes=5))
        new = self.claim()
        self.assertFalse(draw_for_one_turn(self.source_pdf.pk, old))
        self.assertEqual(list_drawn_pages(self.source_pdf), [])
        draw_until_done(self.source_pdf.pk, new)
        self.assertEqual(list_drawn_pages(self.source_pdf), [1, 2, 3])

    def test_a_turn_ends_when_its_time_is_up(self):
        drawing_id = self.claim()
        self.assertTrue(draw_for_one_turn(self.source_pdf.pk, drawing_id, seconds=-1))
        self.source_pdf.refresh_from_db()
        self.assertIsNone(self.source_pdf.drawing_ended_at)

    def test_the_celery_task_goes_back_to_the_queue_until_all_is_drawn(self):
        arguments = [str(self.source_pdf.pk), str(self.claim())]
        with (
            mock.patch("api.tasks.draw_for_one_turn", side_effect=[True, False]),
            mock.patch.object(draw_pages_task, "apply_async") as send,
        ):
            draw_pages_task(*arguments)
            send.assert_called_once_with(args=arguments)
            draw_pages_task(*arguments)
            send.assert_called_once()

    def test_a_page_that_cannot_be_drawn_does_not_stop_the_others(self):
        def render(document, pdf_page):
            if pdf_page == 2:
                raise RuntimeError("broken page")
            return make_png_bytes()

        with mock.patch.object(drawing, "render_page_from", side_effect=render), self.assertLogs(drawing.logger):
            draw_until_done(self.source_pdf.pk, self.claim())
        self.assertEqual(list_drawn_pages(self.source_pdf), [1, 3])
        self.assertIsNone(claim_drawing(self.source_pdf))

    def test_a_pdf_deleted_meanwhile_leaves_no_image(self):
        SourcePdf.objects.filter(pk=self.source_pdf.pk).delete()
        self.assertFalse(draw_for_one_turn(self.source_pdf.pk, uuid.uuid4()))

    def test_the_command_draws_what_is_missing(self):
        draw_until_done(self.source_pdf.pk, self.claim())
        get_file_storage().delete(f"pages/{self.source_pdf.sha256}/0002.png")
        call_command("draw_page_images", "--dry-run", stdout=io.StringIO())
        self.assertEqual(list_stored_images(), ["0001.png", "0003.png"])
        call_command("draw_page_images", stdout=io.StringIO())
        self.assertEqual(list_stored_images(), ["0001.png", "0002.png", "0003.png"])


@override_settings(KEEP_PAGE_IMAGES=True)
class DeletePageImagesTests(RemoteFilesMixin, MediaTestCase):
    def test_the_images_go_with_the_last_mushaf_of_the_pdf(self):
        pdf = make_pdf_bytes(2)
        first, second = create_mushaf_of(pdf, "First"), create_mushaf_of(pdf, "Second")
        load_page_image(first, 1)
        delete_mushaf(first.pk, user=default_user())
        self.assertEqual(list_stored_images(), ["0001.png"])
        delete_mushaf(second.pk, user=default_user())
        self.assertEqual(list(get_file_storage().list_files()), [])
        self.assertFalse(SourcePdf.objects.exists())


class PageImageApiTests(RemoteFilesMixin, ApiTestCase):
    def setUp(self):
        super().setUp()
        self.mushaf = create_mushaf_of(make_pdf_bytes(4))
        self.sha = self.mushaf.pdf_sha256

    def get(self, path: str):
        return self.client.get(f"/api/mushafs/{self.mushaf.pk}/{path}")

    def test_one_page_as_a_pdf_of_its_own(self):
        response = self.get("pages/3/pdf")
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "application/pdf"))
        with fitz.open(stream=response.content, filetype="pdf") as cut:
            self.assertEqual(cut.page_count, 1)
            self.assertEqual(render_page_from(cut, 1), load_page_image(self.mushaf, 3))
        self.assertEqual(self.get("pages/9/pdf").status_code, 404)

    @override_settings(KEEP_PAGE_IMAGES=False)
    def test_the_image_itself_when_images_are_not_kept(self):
        response = self.get("pages/1/image")
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/png"))
        described = self.get("page-images").json()
        self.assertEqual((described["is_kept"], described["drawn_pdf_pages"]), (False, []))

    @override_settings(KEEP_PAGE_IMAGES=True)
    def test_the_way_to_the_kept_image_drawn_first_if_needed(self):
        response = self.get("pages/3/image")
        self.assertRedirects(response, f"{FAKE_BUCKET_URL}/pages/{self.sha}/0003.png", fetch_redirect_response=False)
        self.assertEqual(list_stored_images(), ["0003.png"])
        self.assertEqual(self.get("pages/9/image").status_code, 404)

    @override_settings(KEEP_PAGE_IMAGES=True, JOB_RUNNER="inline")
    def test_the_owner_who_asks_for_the_list_starts_the_drawing(self):
        Page.objects.create(mushaf=self.mushaf, page_number=2, source_pdf_page=4)
        with self.captureOnCommitCallbacks(execute=True):
            described = self.get("page-images").json()
        self.assertEqual((described["drawn_pdf_pages"], described["is_drawing"]), ([], True))
        self.assertEqual(
            self.get("page-images").json(),
            {
                "is_kept": True,
                "folder_url": f"{FAKE_BUCKET_URL}/pages/{self.sha}",
                "pdf_page_count": 4,
                "drawn_pdf_pages": [1, 2, 3, 4],
                "is_drawing": False,
                "moved_pages": {"2": 4},
            },
        )

    @override_settings(KEEP_PAGE_IMAGES=True, JOB_RUNNER="inline")
    def test_nobody_else_starts_it(self):
        self.client.force_login(make_user("reader@example.com"))
        self.assertEqual(self.get("page-images").status_code, 404)
        Mushaf.objects.update(visibility=VisibilityChoices.PUBLISHED)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertFalse(self.get("page-images").json()["is_drawing"])
        self.assertEqual(list_stored_images(), [])

    @override_settings(KEEP_PAGE_IMAGES=True)
    def test_the_gallery_leads_to_the_kept_image_too(self):
        Mushaf.objects.update(visibility=VisibilityChoices.PUBLISHED)
        self.client.logout()
        response = self.client.get(f"/api/gallery/{self.mushaf.pk}/pages/1/image")
        self.assertEqual(response["Location"], f"{FAKE_BUCKET_URL}/pages/{self.sha}/0001.png")
        self.assertIn("public", response["Cache-Control"])


class KeepImageTests(RemoteFilesMixin, MediaTestCase):
    def test_an_image_saved_after_its_pdf_was_deleted_is_deleted_again(self):
        # Never saved, as if another process had deleted it a moment ago.
        gone = SourcePdf(sha256="ab", file="pdfs/ab.pdf", size_bytes=1, page_count=1)
        with mock.patch.object(PdfPageImage.objects, "get_or_create", side_effect=IntegrityError("no such PDF")):
            self.assertFalse(keep_image(gone, 1, make_png_bytes()))
        self.assertEqual(list_stored_images(), [])
