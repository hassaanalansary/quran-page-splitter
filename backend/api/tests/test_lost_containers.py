"""A container that ends before its job does: who goes on, and from where.

No container runs here. A test is the container: it claims the job, works on some pages and
is gone, and then says what the Worker would say (``POST /api/containers/…/ended``).
"""

from __future__ import annotations

import json
import random
import uuid
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.db import OperationalError as DatabaseLostError
from django.test import Client, override_settings
from django.utils import timezone

from api.models import Line, ProcessingRun, ProcessJob, Segment, SourcePdf
from api.services.files.stored_files import get_file_storage
from api.services.jobs.claiming import claim_queued_job
from api.services.jobs.container_jobs import name_container_worker
from api.services.jobs.container_stop import StopRequest
from api.services.jobs.dead_jobs import mark_dead_jobs_interrupted
from api.services.jobs.kinds.calibration_batch import run_calibration_batch_job
from api.services.jobs.kinds.detection import start_detection_job
from api.services.page_images.drawing import is_being_drawn
from api.services.page_images.drawing_dispatch import start_drawing_if_needed
from api.services.page_images.source_pdfs import find_source_pdf_of_mushaf
from api.services.run_logs import locate_run_log
from api.tasks import rescue_late_drawing_task
from api.tests.fake_remote_storage import RemoteFilesMixin
from api.tests.helpers import MediaTransactionTestCase, default_user, delete_all_jobs, make_pdf_bytes
from api.tests.test_container_jobs import ASK_WORKER, RESCUE, ContainerJobsTestCase, answer
from api.tests.test_page_images import create_mushaf_of
from api.tests.test_process_jobs import _add_templates, _mushaf, _params
from core.page_detection import BBox, ExportConfig, LineResult, Pipeline, SegmentResult
from core.page_detection.coordinate_exporter import collect_page_coordinates, track_positions
from quran.services import suras

TOKEN = "worker-token"
WORD_BATCH = "api.services.jobs.kinds.calibration_batch"
DRAW_HERE = "api.tasks.draw_pages_task.apply_async"
RESCUE_DRAWING = "api.tasks.rescue_late_drawing_task.apply_async"


def tell_django(path: str, body: dict, *, token: str = TOKEN):
    """As the Worker calls it: from outside, with no session and no CSRF cookie."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return Client(enforce_csrf_checks=True).post(
        f"/api/containers/{path}", data=json.dumps(body), content_type="application/json", headers=headers
    )


def ask_django_if_at_work(kind: str, task_id: uuid.UUID, *, token: str = TOKEN) -> bool | None:
    """The Worker's question about each container, once a minute. None: it was not answered."""
    response = Client().get(f"/api/containers/{kind}/{task_id}/at-work", headers={"Authorization": f"Bearer {token}"})
    return response.json()["at_work"] if response.status_code == 200 else None


@override_settings(CONTAINER_SILENCE_TIMEOUT_SECONDS=180, JOB_HEARTBEAT_TIMEOUT_SECONDS=300)
class SilentContainerTests(ContainerJobsTestCase):
    """A container that hangs is stopped, and not paid for until its six hours are over."""

    def is_at_work(self, job: ProcessJob, *, silent_for: int = 0, **fields) -> bool | None:
        last_sign = timezone.now() - timedelta(seconds=silent_for)
        ProcessJob.objects.filter(pk=job.pk).update(heartbeat_at=last_sign, dispatched_at=last_sign, **fields)
        return ask_django_if_at_work("jobs", job.id)

    def test_a_container_works_as_long_as_its_job_moves(self):
        job = self.start("A")
        self.assertTrue(self.is_at_work(job))  # it is starting
        claim_queued_job(job.id, name_container_worker(job.id))
        self.assertTrue(self.is_at_work(job, silent_for=170))
        self.assertFalse(self.is_at_work(job, silent_for=190))

    def test_a_container_whose_job_is_not_its_own_any_more_is_not_at_work(self):
        job = self.start("A")
        self.assertFalse(self.is_at_work(job, runs_in_container=False))  # given to Celery
        self.assertFalse(self.is_at_work(job, state="running", claimed_by_worker="celery@droplet"))
        self.assertFalse(ask_django_if_at_work("jobs", uuid.uuid4()))

    def test_a_job_whose_container_hangs_goes_on_in_another(self):
        """The Worker looks once a minute, so it may find out after 4 minutes. That is still
        before anybody calls the job interrupted."""
        job = self.start("A")
        claim_queued_job(job.id, name_container_worker(job.id))
        self.assertFalse(self.is_at_work(job, silent_for=240))
        mark_dead_jobs_interrupted()
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            self.assertTrue(tell_django(f"jobs/{job.id}/ended", {"failures": 1}).json()["start_again"])
        self.assertTrue(ask_django_if_at_work("jobs", job.id))

    def test_only_the_worker_may_ask(self):
        self.assertIsNone(ask_django_if_at_work("jobs", self.start("A").id, token="wrong"))


class LostContainerTests(ContainerJobsTestCase):
    def claim_and_lose(self, name: str = "A", **fields) -> ProcessJob:
        job = self.start(name)
        claim_queued_job(job.id, name_container_worker(job.id))
        ProcessJob.objects.filter(pk=job.pk).update(current_page=7, **fields)
        return job

    def end(self, job: ProcessJob, *, failures: int = 1) -> bool:
        response = tell_django(f"jobs/{job.id}/ended", {"failures": failures, "reason": "exit code 137"})
        self.assertEqual(response.status_code, 200, response.content)
        job.refresh_from_db()
        return bool(response.json()["start_again"])

    def test_only_the_worker_may_say_so(self):
        job = self.claim_and_lose()
        for token in ("", "wrong", "worker-tokén"):
            with self.subTest(token=token):
                self.assertEqual(tell_django(f"jobs/{job.id}/ended", {"failures": 1}, token=token).status_code, 401)
        with override_settings(JOBS_WORKER_TOKEN=""):
            self.assertEqual(tell_django(f"jobs/{job.id}/ended", {"failures": 1}, token="").status_code, 401)
        # Being signed in is not enough either.
        self.client.force_login(default_user())
        response = self.client.post(f"/api/containers/jobs/{job.id}/ended", {}, content_type="application/json")
        self.assertEqual(response.status_code, 401)

    def test_a_job_that_is_done_needs_no_other_container(self):
        job = self.claim_and_lose()
        ProcessJob.objects.filter(pk=job.pk).update(state="completed")
        self.assertFalse(self.end(job))
        self.assertEqual(job.state, "completed")
        self.assertFalse(tell_django(f"jobs/{uuid.uuid4()}/ended", {"failures": 1}).json()["start_again"])

    def test_a_lost_container_is_replaced(self):
        job = self.claim_and_lose(pages_saved=6)
        began_at = ProcessJob.objects.get(pk=job.pk).run_started_at
        self.rescue.reset_mock()
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            self.assertTrue(self.end(job, failures=2))
        self.assertEqual((job.state, job.runs_in_container, job.claimed_by_worker), ("queued", True, ""))
        self.assertEqual((job.pages_saved, job.current_page), (6, 7))
        self.rescue.assert_called_once()  # this one may be late too
        claimed = claim_queued_job(job.id, name_container_worker(job.id))
        self.assertEqual(claimed.run_started_at, began_at)

    def test_the_third_one_that_is_lost_ends_the_job(self):
        job = self.claim_and_lose()
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            self.assertFalse(self.end(job, failures=3))
        self.assertEqual((job.state, job.stopped_on_page), ("interrupted", 7))
        self.assertEqual(job.error, "The machine running this job stopped 3 times.")

    def test_a_cancelled_job_is_not_begun_again(self):
        job = self.claim_and_lose(cancel_requested=True)
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            self.assertFalse(self.end(job))
        self.assertEqual((job.state, job.stopped_on_page), ("cancelled", 7))

    def test_celery_takes_a_job_that_its_container_never_took(self):
        job = self.start("A")
        with self.assertLogs("api.services.jobs", "WARNING"):
            self.assertFalse(self.end(job))
        self.assertEqual((job.state, job.runs_in_container), ("queued", False))
        self.publish.assert_called_once()

    def test_a_job_that_celery_has_is_left_to_it(self):
        job = self.claim_and_lose(claimed_by_worker="celery@droplet", runs_in_container=False)
        self.assertFalse(self.end(job))
        self.assertEqual((job.state, job.claimed_by_worker), ("running", "celery@droplet"))


class PaperPages:
    """Stands in for the engine's page work. Each page of a made-up book has its lines,
    and ``track_positions`` walks them as it walks real ones."""

    def __init__(self, book: list[list[tuple[str, int]]]) -> None:
        self.book = book
        self.pages_seen: list[int] = []
        self.dies_at_page: int | None = None
        self.death: BaseException = DatabaseLostError("the tunnel dropped")

    def process(self, ctx, tracker, **options) -> dict:
        if ctx.page_index == self.dies_at_page:
            self.dies_at_page = None
            raise self.death
        self.pages_seen.append(ctx.page_index)
        box = BBox(0, 0, 10, 10)
        ctx.lines = [
            LineResult(
                bbox=box,
                line_index=number,
                is_sura=kind == "header",
                segments=[SegmentResult(box, has_separator=True)] * separators + [SegmentResult(box, False)],
            )
            for number, (kind, separators) in enumerate(self.book[ctx.page_index - 1], start=1)
        ]
        ctx.binary[:] = 0
        track_positions(ctx, tracker)
        self.tracker = tracker
        return {"status": "success", "coordinates": collect_page_coordinates(ctx)}


def make_up_book(pages: int, seed: int) -> list[list[tuple[str, int]]]:
    """Headers, besmellas and ayas in any order, a header as a page's last line included."""
    dice = random.Random(seed)
    return [
        [("header", 0) if dice.random() < 0.3 else ("text", dice.choice((0, 0, 1, 2))) for _ in range(4)]
        for _ in range(pages)
    ]


@override_settings(
    PROCESS_JOBS_INLINE=False,
    JOB_RUNNER="celery",
    LONG_JOB_RUNNER="container",
    JOBS_WORKER_TOKEN=TOKEN,
    STORE_RUN_LOGS=True,
)
class DetectionGoesOnTests(RemoteFilesMixin, MediaTransactionTestCase):
    """A detection that loses its container ends as one that never did."""

    PAGES = 6

    def setUp(self):
        super().setUp()
        suras.seed_reference_data()
        delete_all_jobs()
        self.addCleanup(delete_all_jobs)
        for target, options in ((ASK_WORKER, {"return_value": answer(202)}), (RESCUE, {})):
            patch = mock.patch(target, **options)
            patch.start()
            self.addCleanup(patch.stop)
        signals = mock.patch("api.services.jobs.container_run.stop_at_next_page_on_sigterm")
        signals.start()
        self.addCleanup(signals.stop)
        self.addCleanup(setattr, StopRequest, "was_received", False)

    def start_detection(self, name: str, pages: PaperPages) -> ProcessJob:
        mushaf = _mushaf(pages=self.PAGES)
        mushaf.name = name
        mushaf.save(update_fields=["name"])
        _add_templates(mushaf)
        export = ExportConfig(export_images=False, export_coordinates=True, start_sura=1, start_aya=1)
        pipeline = Pipeline(processor=pages, export_config=export)  # type: ignore[arg-type]
        patch = mock.patch("api.services.processing.build_pipeline", return_value=pipeline)
        patch.start()
        self.addCleanup(patch.stop)
        return start_detection_job(mushaf, _params(1, self.PAGES), user=default_user())

    def read_result(self, job: ProcessJob) -> dict:
        job.refresh_from_db()
        lines = Line.objects.filter(page__mushaf=job.mushaf).order_by("page__page_number", "line_number")
        segments = Segment.objects.filter(line__page__mushaf=job.mushaf)
        return {
            "state": (job.state, job.pages_saved, job.end_sura, job.end_aya),
            "lines": list(lines.values_list("page__page_number", "line_number", "type", "sura")),
            "ayas": sorted(
                segments.values_list("line__page__page_number", "line__line_number", "segment_order", "aya_number")
            ),
        }

    def test_it_continues_from_the_next_page_as_if_nothing_had_happened(self):
        for seed in range(4):
            book = make_up_book(self.PAGES, seed)
            whole = self.start_detection(f"whole {seed}", PaperPages(book))
            call_command("run_job", str(whole.id))
            expected = self.read_result(whole)
            self.assertEqual(expected["state"][:2], ("completed", self.PAGES))

            for dies_at_page in range(1, self.PAGES + 1):
                with self.subTest(seed=seed, dies_at_page=dies_at_page):
                    pages = PaperPages(book)
                    pages.dies_at_page = dies_at_page
                    job = self.start_detection(f"cut {seed} {dies_at_page}", pages)
                    with self.assertRaises(DatabaseLostError):
                        call_command("run_job", str(job.id))
                    with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
                        ended = tell_django(f"jobs/{job.id}/ended", {"failures": 1})
                    self.assertTrue(ended.json()["start_again"])
                    call_command("run_job", str(job.id))

                    self.assertEqual(self.read_result(job), expected)
                    # No page twice, and every page with its own number.
                    self.assertEqual(pages.pages_seen, list(range(1, self.PAGES + 1)))
                    self.assertEqual(ProcessingRun.objects.filter(mushaf=job.mushaf).count(), 1)

    def test_a_container_that_is_taken_back_stops_between_two_pages(self):
        pages = PaperPages(make_up_book(self.PAGES, 1))
        job = self.start_detection("A", pages)

        def be_stopped_at_page_3(ctx, tracker, **options):
            if ctx.page_index == 3:
                StopRequest.was_received = True
            return PaperPages.process(pages, ctx, tracker, **options)

        pages.process = be_stopped_at_page_3
        with self.assertLogs("api.services.jobs.container_stop", "WARNING"), self.assertRaises(SystemExit) as end:
            call_command("run_job", str(job.id))
        self.assertEqual((end.exception.code, pages.pages_seen), (75, [1, 2, 3]))

        StopRequest.was_received = False
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            self.assertTrue(tell_django(f"jobs/{job.id}/ended", {"failures": 0}).json()["start_again"])
        call_command("run_job", str(job.id))
        self.assertEqual(pages.pages_seen, list(range(1, self.PAGES + 1)))

    def test_the_run_of_a_job_that_is_given_up_is_closed_and_numbered(self):
        pages = PaperPages([[("text", 1)]] * self.PAGES)
        pages.dies_at_page = 4
        job = self.start_detection("A", pages)
        with self.assertRaises(DatabaseLostError):
            call_command("run_job", str(job.id))
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            tell_django(f"jobs/{job.id}/ended", {"failures": 3})

        job.refresh_from_db()
        self.assertEqual((job.state, job.stopped_on_page, job.pages_saved), ("interrupted", 4, 3))
        self.assertEqual(job.run.status, "interrupted")
        ayas = Segment.objects.filter(line__page__mushaf=job.mushaf, has_separator=True)
        self.assertEqual(sorted(ayas.values_list("aya_number", flat=True)), [1, 2, 3])

    def test_cancelling_between_two_containers_closes_the_run_too(self):
        pages = PaperPages([[("text", 1)]] * self.PAGES)
        pages.dies_at_page = 4
        job = self.start_detection("A", pages)
        with self.assertRaises(DatabaseLostError):
            call_command("run_job", str(job.id))
        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            tell_django(f"jobs/{job.id}/ended", {"failures": 1})
        self.client.force_login(default_user())
        response = self.client.post(f"/api/mushafs/{job.mushaf_id}/process/cancel")
        self.assertEqual(response.status_code, 200, response.content)
        job.refresh_from_db()
        self.assertEqual((job.state, job.stopped_on_page, job.run.status), ("cancelled", 4, "cancelled"))

    def test_the_log_is_one_and_arrives_when_the_run_ends(self):
        pages = PaperPages(make_up_book(self.PAGES, 1))
        pages.dies_at_page = 3
        self.client.force_login(default_user())
        job = self.start_detection("A", pages)
        with self.assertRaises(DatabaseLostError):
            call_command("run_job", str(job.id))
        job.refresh_from_db()
        self.lose_the_machine(job)

        early = self.client.get(f"/api/mushafs/{job.mushaf_id}/runs/{job.run_id}/log/tail")
        self.assertEqual(early.status_code, 404)
        self.assertIn("arrives here when the run ends", early.json()["detail"])

        with self.assertLogs("api.services.jobs.container_endings", "WARNING"):
            tell_django(f"jobs/{job.id}/ended", {"failures": 1})
        call_command("run_job", str(job.id))
        self.lose_the_machine(job)

        log = self.client.get(f"/api/mushafs/{job.mushaf_id}/runs/{job.run_id}/log/tail").json()["text"]
        for page in range(1, self.PAGES + 1):
            self.assertIn(f"{page}.png", log)

    @staticmethod
    def lose_the_machine(job: ProcessJob) -> None:
        assert job.run is not None
        locate_run_log(job.run.log_path).unlink()

    @override_settings(RUN_LOG_RETENTION=2)
    def test_old_logs_leave_the_storage(self):
        for number in range(3):
            job = self.start_detection(f"M{number}", PaperPages([[("text", 1)]] * self.PAGES))
            call_command("run_job", str(job.id))
        self.assertEqual(len(list(get_file_storage().list_files("run_logs"))), 2)


class WordBatchGoesOnTests(ContainerJobsTestCase):
    def test_pages_that_were_dealt_with_are_not_done_again(self):
        job = self.start("A")
        ProcessJob.objects.filter(pk=job.pk).update(
            state="running",
            params={"refresh": False},
            page_range_end=6,
            report={"processed": [1], "failed": [{"page": 2, "error": "x"}], "skipped": {"not_reviewed": [3]}},
        )
        job.refresh_from_db()
        with mock.patch(f"{WORD_BATCH}.decide_batch_page_when_reached", return_value=("approved", 1)) as decide:
            run_calibration_batch_job(job)
        self.assertEqual([call.args[1] for call in decide.call_args_list], [4, 5, 6])
        job.refresh_from_db()
        self.assertEqual((job.state, job.pages_saved), ("completed", 1))
        self.assertEqual(job.report["skipped"], {"not_reviewed": [3], "approved": [4, 5, 6]})


@override_settings(
    KEEP_PAGE_IMAGES=True,
    PROCESS_JOBS_INLINE=False,
    JOB_RUNNER="celery",
    PAGE_DRAWING_RUNNER="container",
    JOBS_WORKER_URL="https://jobs.example.com",
    JOBS_WORKER_TOKEN=TOKEN,
    CONTAINER_START_TIMEOUT_SECONDS=30,
)
class ContainerDrawingTests(RemoteFilesMixin, MediaTransactionTestCase):
    """The pages of a PDF, drawn by the small container."""

    def setUp(self):
        super().setUp()
        for name, target in (("ask_worker", ASK_WORKER), ("draw_here", DRAW_HERE), ("rescue", RESCUE_DRAWING)):
            patch = mock.patch(target)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)
        self.ask_worker.return_value = answer(202)
        self.source_pdf = find_source_pdf_of_mushaf(create_mushaf_of(make_pdf_bytes(3)))

    def start_drawing(self) -> uuid.UUID:
        self.assertTrue(start_drawing_if_needed(self.source_pdf))
        return self.find_drawing()

    def find_drawing(self) -> uuid.UUID:
        self.source_pdf.refresh_from_db()
        drawing_id: uuid.UUID | None = self.source_pdf.drawing_id
        assert drawing_id is not None
        return drawing_id

    def report(self, drawing_id: uuid.UUID, body: dict):
        return tell_django(f"drawings/{drawing_id}/reports", body)

    def be_silent(self, seconds: int) -> None:
        SourcePdf.objects.update(drawing_seen_at=timezone.now() - timedelta(seconds=seconds))

    def test_the_worker_hears_which_pdf_and_where_its_pages_go(self):
        drawing_id = self.start_drawing()
        (url,), options = self.ask_worker.call_args
        self.assertEqual(url, f"https://jobs.example.com/drawings/{drawing_id}")
        sha256 = self.source_pdf.sha256
        self.assertEqual(
            options["json"], {"pdf": f"pdfs/{sha256}.pdf", "pdf_sha256": sha256, "pages_folder": f"pages/{sha256}"}
        )
        self.draw_here.assert_not_called()
        self.rescue.assert_called_once_with(args=[str(drawing_id)], countdown=31)

    def test_the_drawing_happens_here_when_no_container_starts(self):
        self.ask_worker.return_value = answer(500)
        with self.assertLogs("api.services.page_images.container_drawing", "WARNING"):
            drawing_id = self.start_drawing()
        self.draw_here.assert_called_once_with(args=[str(self.source_pdf.pk), str(drawing_id)])

    def test_the_reports_from_the_first_to_the_last(self):
        drawing_id = self.start_drawing()
        self.assertEqual(self.report(drawing_id, {"started": True}).status_code, 200)
        self.assertEqual(self.report(drawing_id, {"page_count": 3}).json(), {"drawn_pages": []})
        for page in (1, 3, 3):  # a report may be sent twice
            self.report(drawing_id, {"drawn_page": page, "width": 2480, "height": 3508})
        self.assertEqual(self.report(drawing_id, {"page_count": 3}).json(), {"drawn_pages": [1, 3]})
        self.assertTrue(is_being_drawn(self.find_source_pdf()))
        self.report(drawing_id, {"finished": True})
        self.assertIsNotNone(self.find_source_pdf().drawing_ended_at)
        self.assertEqual(self.report(drawing_id, {"finished": True}).status_code, 410)

    def find_source_pdf(self) -> SourcePdf:
        return SourcePdf.objects.get(pk=self.source_pdf.pk)

    def test_a_pdf_that_cannot_be_drawn_is_not_tried_again(self):
        with self.assertLogs("api.services.page_images.container_drawing", "ERROR"):
            self.report(self.start_drawing(), {"error": "needs_password"})
        self.assertFalse(start_drawing_if_needed(self.source_pdf))

    def test_only_the_worker_may_report(self):
        path = f"drawings/{self.start_drawing()}/reports"
        self.assertEqual(tell_django(path, {"drawn_page": 1}, token="wrong").status_code, 401)

    def test_a_silent_container_is_replaced_and_told_to_stop(self):
        old = self.start_drawing()
        self.be_silent(20)
        rescue_late_drawing_task(str(old))
        self.draw_here.assert_not_called()

        self.be_silent(40)
        with self.assertLogs("api.services.page_images.lost_drawings", "WARNING"):
            rescue_late_drawing_task(str(old))
        new = self.find_drawing()
        self.assertNotEqual(new, old)
        self.draw_here.assert_called_once_with(args=[str(self.source_pdf.pk), str(new)])
        self.assertEqual(self.report(old, {"drawn_page": 1, "width": 1, "height": 1}).status_code, 410)

    def test_a_lost_container_is_replaced_twice_and_then_celery_draws(self):
        drawing_id = self.start_drawing()
        with self.assertLogs("api.services.page_images.lost_drawings", "WARNING"):
            answers = [
                tell_django(f"drawings/{drawing_id}/ended", {"failures": failures}).json()["start_again"]
                for failures in (1, 2, 3)
            ]
        self.assertEqual(answers, [True, True, False])
        self.draw_here.assert_called_once()

    def test_a_drawing_that_hangs_or_is_somebody_elses_is_not_at_work(self):
        drawing_id = self.start_drawing()
        self.be_silent(170)
        self.assertTrue(ask_django_if_at_work("drawings", drawing_id))
        self.be_silent(190)
        self.assertFalse(ask_django_if_at_work("drawings", drawing_id))
        self.report(drawing_id, {"finished": True})
        self.assertFalse(ask_django_if_at_work("drawings", drawing_id))

    def test_a_container_that_is_done_is_not_replaced(self):
        drawing_id = self.start_drawing()
        self.report(drawing_id, {"finished": True})
        self.assertFalse(tell_django(f"drawings/{drawing_id}/ended", {"failures": 1}).json()["start_again"])
        self.draw_here.assert_not_called()
