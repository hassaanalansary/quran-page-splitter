"""Tests for the files a job in a container borrows from the server and sends back.

Both ends run in this process. The server is a real one on a local port, with the test's
media folder. The container's disk is another temporary folder.
"""

import os
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar
from unittest import mock

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import LiveServerTestCase, SimpleTestCase, override_settings
from django.utils import timezone

from api.models import Mushaf, ProcessingRun, ProcessJob
from api.services import run_logs
from api.services.job_files.droplet_storage import DropletBackedStorage
from api.services.job_files.run_files import send_run_debug_images, send_run_log
from api.services.job_files.upload import upload_job_file
from api.services.jobs.container_jobs import name_container_worker
from api.tests.helpers import ApiTestCase, _FilesystemIsolation, bare_mushaf, create_job_row, default_user

TOKEN = "files-token"


def create_job_in_container(mushaf: Mushaf, *, log_path: str = "runs/20261226-120000-abc123.log") -> ProcessJob:
    """A job that its container is working on, with its processing run."""
    job = create_job_row(mushaf)
    run = ProcessingRun.objects.create(
        mushaf=mushaf, settings={}, page_range_start=1, page_range_end=1, status="running", log_path=log_path
    )
    ProcessJob.objects.filter(pk=job.pk).update(
        state="running",
        run=run,
        runs_in_container=True,
        run_started_at=timezone.now(),
        heartbeat_at=timezone.now(),
        claimed_by_worker=name_container_worker(job.id),
    )
    job.refresh_from_db()
    return job


@override_settings(JOB_FILES_TOKEN=TOKEN)
class ReceiveJobFileTests(ApiTestCase):
    """``PUT /api/internal/job-files/<name>``."""

    def setUp(self):
        super().setUp()
        self.mushaf = bare_mushaf()
        self.job = create_job_in_container(self.mushaf)

    def put(self, name: str, content: bytes = b"new", *, token: str = TOKEN, job_id=None, **headers):
        return self.client.put(
            f"/api/internal/job-files/{name}",
            content,
            content_type="application/octet-stream",
            headers={"Authorization": f"Bearer {token}", "X-Job-Id": str(job_id or self.job.id), **headers},
        )

    def read_media(self, name: str) -> bytes:
        return (Path(settings.MEDIA_ROOT) / name).read_bytes()

    def test_a_file_of_the_jobs_mushaf_replaces_the_one_there(self):
        name = f"mushafs/{self.mushaf.id}/lines/page-0001/line-01.png"
        for content in (b"first", b"second"):
            self.assertEqual(self.put(name, content).status_code, 204)
            self.assertEqual(self.read_media(name), content)
        path = Path(settings.MEDIA_ROOT) / name
        # nginx runs as another user, and must be able to read it.
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
        self.assertEqual([entry.name for entry in path.parent.iterdir()], ["line-01.png"])

    def test_the_runs_log_and_debug_images_go_where_a_run_here_puts_them(self):
        self.assertEqual(self.put("runs/20261226-120000-abc123.log", b"trace\n").status_code, 204)
        self.assertEqual(self.put("run_debug/20261226-120000-abc123/page_0001/a.png").status_code, 204)

        self.assertEqual((run_logs.runs_dir() / "20261226-120000-abc123.log").read_bytes(), b"trace\n")
        self.assertEqual(self.read_media("run_debug/20261226-120000-abc123/page_0001/a.png"), b"new")

    @override_settings(RUN_LOG_RETENTION=1)
    def test_the_log_of_a_new_run_prunes_the_old_ones(self):
        run_logs.runs_dir().mkdir(parents=True, exist_ok=True)
        old = run_logs.runs_dir() / "20200101-000000-old000.log"
        old.write_text("old")
        os.utime(old, (0, 0))
        self.put("runs/20261226-120000-abc123.log")
        self.assertEqual([path.name for path in run_logs.runs_dir().glob("*.log")], ["20261226-120000-abc123.log"])

    def test_nothing_outside_the_jobs_own_files_is_taken(self):
        theirs = bare_mushaf("Theirs")
        for name in (
            "pdfs/abc.pdf",
            f"mushafs/{theirs.id}/lines/page-0001/line-01.png",
            f"mushafs/{self.mushaf.id}/../{theirs.id}/thumbnail.png",
            f"mushafs/{self.mushaf.id}",
            "runs/20200101-000000-other0.log",
            "run_debug/20200101-000000-other0/a.png",
            "quran.log",
        ):
            with self.subTest(name=name):
                self.assertEqual(self.put(name).status_code, 403)
                self.assertFalse((Path(settings.MEDIA_ROOT) / name).is_file())

    def test_a_runs_row_cannot_open_other_files(self):
        """The container writes that row, so its log path is not to be trusted."""
        ProcessingRun.objects.filter(pk=self.job.run_id).update(log_path="pdfs/abc.pdf")
        self.assertEqual(self.put("pdfs/abc.pdf").status_code, 403)

    def test_the_token_is_needed(self):
        name = f"mushafs/{self.mushaf.id}/a.png"
        self.assertEqual(self.put(name, token="wrong").status_code, 401)
        # A signed-in browser has no business here either.
        self.assertEqual(self.client.put(f"/api/internal/job-files/{name}", b"x").status_code, 401)
        with override_settings(JOB_FILES_TOKEN=""):
            self.assertEqual(self.put(name, token="").status_code, 401)
        self.assertEqual(self.put(name).status_code, 204)

    def test_only_a_job_running_in_its_container_may_send(self):
        name = f"mushafs/{self.mushaf.id}/a.png"
        self.assertEqual(self.put(name, job_id=uuid.uuid4()).status_code, 409)
        ProcessJob.objects.filter(pk=self.job.pk).update(claimed_by_worker="celery@droplet")
        self.assertEqual(self.put(name).status_code, 409)
        ProcessJob.objects.filter(pk=self.job.pk).update(
            claimed_by_worker=name_container_worker(self.job.id), state="interrupted"
        )
        self.assertEqual(self.put(name).status_code, 409)

    def test_a_file_cut_short_does_not_replace_the_one_there(self):
        name = f"mushafs/{self.mushaf.id}/a.png"
        self.put(name, b"whole")
        # The test client cannot send less than it announced, so the reading is cut short.
        with mock.patch("django.http.HttpRequest.read", side_effect=[b"ha", b""]):
            self.assertEqual(self.put(name, b"halves").status_code, 400)
        self.assertEqual(self.read_media(name), b"whole")


class LogOfContainerRunTests(ApiTestCase):
    """The live log viewer while the log is still on the container's disk."""

    def test_it_is_empty_until_the_run_ends_then_missing_if_it_never_came(self):
        mushaf = bare_mushaf(owner=default_user())
        job = create_job_in_container(mushaf)
        tail = f"/api/mushafs/{mushaf.id}/runs/{job.run_id}/log/tail"

        response = self.client.get(tail)
        self.assertEqual((response.status_code, response.json()["text"]), (200, ""))

        ProcessJob.objects.filter(pk=job.pk).update(state="completed")
        self.assertEqual(self.client.get(tail).status_code, 404)


class DropletBackedStorageTests(_FilesystemIsolation, LiveServerTestCase):
    """The storage in the container, over HTTP to the server."""

    def setUp(self):
        self.mushaf = bare_mushaf()
        self.job = create_job_in_container(self.mushaf)
        self.folder = f"mushafs/{self.mushaf.id}"
        disk = tempfile.TemporaryDirectory()
        self.addCleanup(disk.cleanup)
        self.disk = Path(disk.name)
        in_container = override_settings(
            MEDIA_ORIGIN_URL=self.live_server_url, JOB_FILES_TOKEN=TOKEN, CONTAINER_JOB_ID=str(self.job.id)
        )
        in_container.enable()
        self.addCleanup(in_container.disable)
        self.container = DropletBackedStorage(location=self.disk, allow_overwrite=True)

    def test_a_file_is_borrowed_once_and_then_local(self):
        name = default_storage.save(f"{self.folder}/صورة 1.png", ContentFile(b"pixels"))

        path = Path(self.container.path(name))
        self.assertEqual((path.read_bytes(), path.is_relative_to(self.disk)), (b"pixels", True))
        self.assertEqual([entry.name for entry in path.parent.iterdir()], [path.name])

        default_storage.delete(name)
        with self.container.open(name) as handle:
            self.assertEqual(handle.read(), b"pixels")
        self.assertEqual((self.container.exists(name), self.container.size(name)), (True, 6))

    def test_a_file_nobody_has_is_a_missing_file(self):
        self.assertFalse(self.container.exists("pdfs/none.pdf"))
        with self.assertRaises(FileNotFoundError):
            self.container.path("pdfs/none.pdf")
        with self.assertRaises(FileNotFoundError):
            self.container.open("pdfs/none.pdf")

    def test_a_saved_file_is_on_both_disks_under_the_same_name(self):
        name = f"{self.folder}/lines/page-0001/line-01.png"
        for content in (b"first", b"second"):
            self.assertEqual(self.container.save(name, ContentFile(content)), name)
            self.assertEqual((self.disk / name).read_bytes(), content)
            with default_storage.open(name) as handle:
                self.assertEqual(handle.read(), content)

    def test_a_file_the_server_refuses_fails_the_job(self):
        with self.assertRaisesRegex(requests.HTTPError, "403"):
            self.container.save("pdfs/abc.pdf", ContentFile(b"x"))

    def test_a_deleted_file_stays_on_the_server(self):
        name = self.container.save(f"{self.folder}/a.png", ContentFile(b"x"))
        self.container.delete(name)
        self.assertFalse((self.disk / name).exists())
        self.assertTrue(default_storage.exists(name))

    def test_what_a_run_leaves_is_sent_when_it_ends(self):
        log = self.disk / "run.log"
        log.write_text("trace\n")
        send_run_log("runs/20261226-120000-abc123.log", log)
        self.assertEqual((run_logs.runs_dir() / "20261226-120000-abc123.log").read_text(), "trace\n")

    def test_a_log_the_server_refuses_does_not_fail_the_run(self):
        log = self.disk / "run.log"
        log.write_text("trace\n")
        with self.assertLogs("api.services.job_files.run_files", level="WARNING"):
            send_run_log("runs/20200101-000000-other0.log", log)

    def test_debug_images_are_named_by_their_place_in_the_media_folder(self):
        with mock.patch("api.services.job_files.run_files.upload_job_file") as upload:
            image = Path(settings.MEDIA_ROOT) / "run_debug" / "20261226-120000-abc123" / "a.png"
            send_run_debug_images([str(image)])
        upload.assert_called_once_with("run_debug/20261226-120000-abc123/a.png", image)

    def test_on_the_server_itself_nothing_is_sent(self):
        with (
            override_settings(MEDIA_ORIGIN_URL=""),
            mock.patch("api.services.job_files.run_files.upload_job_file") as upload,
        ):
            send_run_log("runs/20261226-120000-abc123.log", self.disk / "run.log")
        upload.assert_not_called()


class ServerBeingDeployed(BaseHTTPRequestHandler):
    """Answers 502 to the first request, as nginx does while Django restarts."""

    bodies: ClassVar[list[bytes]] = []

    def do_PUT(self):
        self.bodies.append(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(502 if len(self.bodies) == 1 else 204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format, *args):
        """Nothing on the console."""


class UploadDuringDeployTests(SimpleTestCase):
    def test_the_whole_file_is_sent_again_after_a_502(self):
        server = HTTPServer(("127.0.0.1", 0), ServerBeingDeployed)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.NamedTemporaryFile() as handle:
            handle.write(b"a whole page")
            handle.flush()
            with override_settings(
                MEDIA_ORIGIN_URL=f"http://127.0.0.1:{server.server_port}", JOB_FILES_TOKEN=TOKEN, CONTAINER_JOB_ID="1"
            ):
                upload_job_file("mushafs/1/a.png", Path(handle.name))
        self.assertEqual(ServerBeingDeployed.bodies, [b"a whole page"] * 2)
