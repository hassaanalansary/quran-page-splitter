"""The program against a pretend R2 and Django, over real HTTP on this machine."""

import hashlib
import tempfile
import threading
import urllib.error
from pathlib import Path
from unittest import TestCase, mock

import fitz  # PyMuPDF

from core.pdf import render_page, render_page_from
from page_drawer import __main__ as program
from page_drawer.tests.pretend_services import PretendServices


def make_pdf(page_count: int, **save_options) -> bytes:
    document = fitz.open()
    for number in range(1, page_count + 1):
        document.new_page().insert_text((72, 72), f"Page {number}")
    return bytes(document.tobytes(**save_options))


class DrawingProgramTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pdf_path = Path(folder.name) / "source.pdf"
        self.pages_folder = Path(folder.name) / "pages"
        self.pages_folder.mkdir()

        self.services = PretendServices(("127.0.0.1", 0), self.pdf_path, self.pages_folder)
        threading.Thread(target=self.services.serve_forever, daemon=True).start()
        self.addCleanup(self.services.server_close)
        self.addCleanup(self.services.shutdown)

        waits = mock.patch("page_drawer.http_requests.SECONDS_BEFORE_EACH_RETRY", (0, 0, 0))
        waits.start()
        self.addCleanup(waits.stop)

    def run_program(self, pdf: bytes, *, pdf_sha256: str = "") -> None:
        self.pdf_path.write_bytes(pdf)
        address = f"http://127.0.0.1:{self.services.server_port}"
        environment = {
            "PDF_URL": f"{address}/mushaf.pdf",
            "PDF_SHA256": pdf_sha256 or hashlib.sha256(pdf).hexdigest(),
            "PAGE_IMAGES_URL": f"{address}/pages",
            "REPORT_URL": f"{address}/report",
        }
        # The signal belongs to the test run, and the logs would fill its output.
        with (
            mock.patch.object(program.os, "environ", environment),
            mock.patch.object(program.signal, "signal"),
            mock.patch.object(program.logging, "basicConfig"),
        ):
            program.main()

    def test_draws_and_reports_every_page(self):
        self.run_program(make_pdf(23))
        self.assertEqual(self.services.reports[:2], [{"started": True}, {"page_count": 23}])
        self.assertEqual(self.services.reports[-1], {"finished": True})
        pages = self.services.reports[2:-1]
        self.assertEqual(sorted(report["drawn_page"] for report in pages), list(range(1, 24)))
        # A page of 595 by 842 points, at 300 dots an inch.
        self.assertEqual({(report["width"], report["height"]) for report in pages}, {(2480, 3509)})
        self.assertEqual(self.services.list_drawn_pages(), list(range(1, 24)))

    def test_an_image_is_the_one_django_draws(self):
        self.run_program(make_pdf(2))
        self.assertEqual((self.pages_folder / "0002.png").read_bytes(), render_page(str(self.pdf_path), 2))

    def test_goes_on_where_another_container_stopped(self):
        (self.pages_folder / "0001.png").write_bytes(b"drawn before")
        self.run_program(make_pdf(3))
        self.assertEqual((self.pages_folder / "0001.png").read_bytes(), b"drawn before")
        self.assertCountEqual([report["drawn_page"] for report in self.services.reports[2:-1]], [2, 3])

    def test_a_page_that_cannot_be_drawn_does_not_stop_the_others(self):
        def fail_at_page_2(document: fitz.Document, pdf_page: int) -> bytes:
            if pdf_page == 2:
                raise RuntimeError("a broken page")
            return render_page_from(document, pdf_page)

        with (
            mock.patch("page_drawer.drawing.render_page_from", side_effect=fail_at_page_2),
            self.assertLogs("page_drawer.drawing", "ERROR"),
        ):
            self.run_program(make_pdf(3))
        self.assertEqual(self.services.list_drawn_pages(), [1, 3])
        self.assertEqual(self.services.reports[-1], {"finished": True})

    def test_a_download_that_was_cut_off_is_tried_again(self):
        self.services.cut_downloads = 1
        with self.assertLogs("page_drawer.http_requests", "WARNING"):
            self.run_program(make_pdf(2))
        self.assertEqual(self.services.list_drawn_pages(), [1, 2])

    def test_a_short_failure_is_tried_again(self):
        self.services.failures.extend([503, 429, 500])
        with self.assertLogs("page_drawer.http_requests", "WARNING") as logs:
            self.run_program(make_pdf(2))
        self.assertEqual(len(logs.records), 3)
        self.assertEqual(self.services.list_drawn_pages(), [1, 2])

    def test_a_long_failure_ends_the_program_with_an_error(self):
        self.services.failures.extend([503] * 4)
        with self.assertLogs("page_drawer.http_requests", "WARNING"), self.assertRaises(urllib.error.HTTPError):
            self.run_program(make_pdf(2))

    def test_a_refused_request_is_not_tried_again(self):
        self.services.failures.append(403)
        with self.assertRaises(urllib.error.HTTPError):
            self.run_program(make_pdf(2))
        self.assertEqual(len(self.services.reports), 1)

    def test_stops_when_the_pdf_is_no_longer_wanted(self):
        self.services.pdf_is_wanted = False
        self.run_program(make_pdf(5))
        self.assertEqual(self.services.reports, [{"started": True}])
        self.assertEqual(self.services.list_drawn_pages(), [])

    def test_stops_when_the_pdf_is_deleted_half_way(self):
        def delete_pdf_at_page_3(page_images_url: str, pdf_page: int, png: bytes) -> None:
            if pdf_page == 3:
                self.services.pdf_is_wanted = False

        with mock.patch("page_drawer.drawing.upload_page_image", side_effect=delete_pdf_at_page_3) as upload:
            self.run_program(make_pdf(23))
        self.assertLess(upload.call_count, 23)

    def test_reports_a_pdf_that_can_never_be_drawn(self):
        locked = make_pdf(1, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="open", owner_pw="own")
        an_image = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4)).tobytes("png")
        for code, pdf, pdf_sha256 in (
            ("not_a_pdf", b"hello", ""),
            ("not_a_pdf", b"", ""),
            ("not_a_pdf", an_image, ""),
            ("needs_password", locked, ""),
            ("wrong_file", make_pdf(1), "0" * 64),
        ):
            with self.subTest(code=code, size=len(pdf)), self.assertLogs(program.logger, "ERROR"):
                self.services.reports.clear()
                self.run_program(pdf, pdf_sha256=pdf_sha256)
                self.assertEqual(self.services.reports, [{"started": True}, {"error": code}])
