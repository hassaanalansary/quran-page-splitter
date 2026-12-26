"""Tests for jobs that run in Cloudflare Containers: how one is sent, what happens when
none can be started, and how they are counted apart from the jobs of this server.

No container runs here. The call to the jobs Worker is replaced, so a job stays ``queued``
until a test claims it, as its container would. The files are ``test_job_files``.
"""

import signal
import threading
import uuid
from datetime import timedelta
from unittest import mock

import requests
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from kombu.exceptions import OperationalError
from ninja.errors import HttpError

from api.models import ProcessJob, ProcessJobKindChoices
from api.services.jobs.admission import refuse_if_queue_is_full, refuse_if_user_has_too_many_jobs
from api.services.jobs.claiming import claim_queued_job
from api.services.jobs.container_jobs import is_run_still_in_container, name_container_worker
from api.services.jobs.container_run import stop_job_on_sigterm
from api.services.jobs.dead_jobs import mark_dead_jobs_interrupted
from api.services.jobs.dispatch import CELERY, CONTAINER, INLINE, choose_long_job_runner, dispatch_job
from api.services.jobs.fresh_connection import use_fresh_database_connection
from api.services.jobs.queue import count_jobs_ahead_in_queue, count_queued_jobs
from api.services.jobs.worker_events import dispatch_long_queued_jobs_again
from api.tests.helpers import (
    FakeJobRunners,
    MediaTestCase,
    MediaTransactionTestCase,
    bare_mushaf,
    complete_job_at_once,
    create_job_row,
    default_user,
    delete_all_jobs,
    make_user,
)
from api.tests.test_job_celery import PUBLISH
from api.tests.test_process_jobs import _add_templates, _mushaf, _params
from quran.services import suras

#: The call to the jobs Worker. Replaced in every test here.
ASK_WORKER = "api.services.jobs.container_dispatch.requests.post"
DISPATCH_LOG = "api.services.jobs.container_dispatch"


def answer(status: int) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    return response


class LongJobRunnerTests(SimpleTestCase):
    @override_settings(PROCESS_JOBS_INLINE=False, JOB_RUNNER="celery")
    def test_an_empty_setting_leaves_the_long_jobs_where_the_others_are(self):
        with override_settings(LONG_JOB_RUNNER=""):
            self.assertEqual(choose_long_job_runner(), CELERY)
        with override_settings(LONG_JOB_RUNNER="container"):
            self.assertEqual(choose_long_job_runner(), CONTAINER)

    @override_settings(PROCESS_JOBS_INLINE=True, LONG_JOB_RUNNER="container")
    def test_inline_wins_over_the_setting(self):
        self.assertEqual(choose_long_job_runner(), INLINE)


@override_settings(
    PROCESS_JOBS_INLINE=False,
    JOB_RUNNER="celery",
    LONG_JOB_RUNNER="container",
    JOBS_WORKER_URL="https://jobs.example.com",
    JOBS_WORKER_TOKEN="worker-token",
    JOB_WORKER_SLOTS=1,
    MAX_ACTIVE_JOBS_PER_USER=1,
    MAX_QUEUED_JOBS=1,
    MAX_CONTAINER_JOBS_PER_USER=2,
    CONTAINER_JOB_SLOTS=3,
)
class ContainerJobsTestCase(FakeJobRunners, MediaTransactionTestCase):
    """The Worker answers 202, and nothing claims a job unless the test does."""

    def setUp(self):
        super().setUp()
        for name, target in (("ask_worker", ASK_WORKER), ("publish", PUBLISH)):
            patch = mock.patch(target)
            setattr(self, name, patch.start())
            self.addCleanup(patch.stop)
        self.ask_worker.return_value = answer(202)

    def start(self, name: str, *, user=None, job_runner=CONTAINER, waited_seconds: int = 0) -> ProcessJob:
        """Start a job as a request would."""
        job = self.start_job_with_runner(bare_mushaf(name), complete_job_at_once, user=user, job_runner=job_runner)
        if waited_seconds:
            ProcessJob.objects.filter(pk=job.pk).update(requested_at=timezone.now() - timedelta(seconds=waited_seconds))
            job.refresh_from_db()
        return job

    def assertRefused(self, start) -> None:
        with self.assertRaises(HttpError) as caught:
            start()
        self.assertEqual(caught.exception.status_code, 429)


class ContainerDispatchTests(ContainerJobsTestCase):
    def test_the_worker_is_asked_for_a_container_by_the_jobs_id(self):
        job = self.start("A")

        self.assertEqual((job.state, job.runs_in_container), ("queued", True))
        (url,), options = self.ask_worker.call_args
        self.assertEqual(url, f"https://jobs.example.com/jobs/{job.id}")
        self.assertEqual(options["headers"], {"Authorization": "Bearer worker-token"})
        self.assertFalse(options["allow_redirects"])
        self.publish.assert_not_called()

    def test_the_job_runs_on_this_server_when_no_container_starts(self):
        """The Worker is down, slow, answers an error, or is a login page."""
        for number, problem in enumerate(
            (requests.ConnectionError("no route"), requests.Timeout("10 s"), answer(500), answer(401), answer(302))
        ):
            with self.subTest(problem=problem), self.assertLogs(DISPATCH_LOG, level="WARNING"):
                self.ask_worker.side_effect = [problem]
                self.publish.reset_mock()
                with override_settings(CONTAINER_JOB_SLOTS=0):
                    job = self.start(f"M{number}")
                job.refresh_from_db()
                self.assertEqual((job.state, job.runs_in_container), ("queued", False))
                self.publish.assert_called_once_with(args=[str(job.id)], task_id=str(job.id))

    @override_settings(JOBS_WORKER_URL="")
    def test_a_missing_worker_address_is_no_container_either(self):
        self.ask_worker.side_effect = requests.exceptions.MissingSchema("Invalid URL")
        with self.assertLogs(DISPATCH_LOG, level="WARNING"):
            self.start("A")
        self.publish.assert_called_once()

    def test_a_call_that_timed_out_may_have_started_the_container(self):
        """The container took the job while the request still waited: Celery must not get it."""

        def start_it_and_time_out(url, **options):
            job_id = uuid.UUID(url.rsplit("/", 1)[1])
            claim_queued_job(job_id, name_container_worker(job_id))
            raise requests.Timeout("10 s")

        self.ask_worker.side_effect = start_it_and_time_out
        with self.assertLogs(DISPATCH_LOG, level="WARNING"):
            job = self.start("A")

        job.refresh_from_db()
        self.assertEqual((job.state, job.runs_in_container), ("running", True))
        self.publish.assert_not_called()

    def test_neither_a_container_nor_a_queue_is_an_error_503(self):
        self.ask_worker.side_effect = requests.ConnectionError("no route")
        self.publish.side_effect = OperationalError("no redis")
        with (
            self.assertLogs("api.services.jobs", level="WARNING"),
            self.assertRaises(HttpError) as caught,
        ):
            self.start("A")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(ProcessJob.objects.get().state, "error")


class ContainerLimitTests(ContainerJobsTestCase):
    """Two container jobs a user and three in all. On this server, one of each."""

    def test_the_jobs_of_a_user_are_counted_apart(self):
        alice = default_user()
        self.start("A", user=alice)
        self.start("B", user=alice)
        self.assertRefused(lambda: self.start("C", user=alice))
        # Her two containers do not stop a page on this server, and that page is her only one.
        self.start("D", user=alice, job_runner=CELERY)
        self.assertRefused(lambda: refuse_if_user_has_too_many_jobs(alice, CELERY))
        # Nor does the page stop anyone's container.
        self.start("E", user=make_user("bob@example.com"))

    def test_exports_do_not_count_as_a_users_container_jobs(self):
        alice = default_user()
        for name in ("A", "B"):
            job = create_job_row(bare_mushaf(name), user=alice, kind=ProcessJobKindChoices.LINE_EXPORT)
            dispatch_job(job, job_runner=CONTAINER)
        refuse_if_user_has_too_many_jobs(alice, CONTAINER)

    def test_one_container_job_too_many_is_refused_whoever_asks(self):
        for name in ("A", "B", "C"):
            self.start(name)
        self.assertRefused(lambda: self.start("D"))
        # There is still room in the queue of this server.
        refuse_if_queue_is_full(CELERY)

    def test_the_queue_of_this_server_does_not_count_containers(self):
        self.start("A", waited_seconds=30)
        waiting = self.start("B", job_runner=CELERY)
        self.assertEqual((count_queued_jobs(), count_jobs_ahead_in_queue(waiting)), (1, 0))
        # And nobody is ahead of a job that waits for its own machine.
        self.assertEqual(count_jobs_ahead_in_queue(self.start("C")), 0)

    def test_a_job_that_fell_back_counts_as_this_servers(self):
        self.ask_worker.return_value = answer(500)
        with self.assertLogs(DISPATCH_LOG, level="WARNING"):
            self.start("A")
        self.assertRefused(lambda: refuse_if_queue_is_full(CELERY))
        refuse_if_queue_is_full(CONTAINER)


@override_settings(JOB_QUEUE_TIMEOUT_SECONDS=600)
class LostContainerTests(ContainerJobsTestCase):
    def test_a_job_whose_container_never_started_is_interrupted(self):
        starting = self.start("A", waited_seconds=20)
        lost = self.start("B", waited_seconds=700)

        with self.assertLogs("api.services.jobs.dead_jobs", level="WARNING"):
            self.assertEqual(mark_dead_jobs_interrupted(), 1)

        lost.refresh_from_db()
        starting.refresh_from_db()
        self.assertEqual((lost.state, lost.error), ("interrupted", "This job's container did not start."))
        self.assertEqual(starting.state, "queued")

    def test_a_running_container_takes_no_slot_of_this_server(self):
        """The one slot here is free, so a job that waited this long for it was lost."""
        running = self.start("A", waited_seconds=700)
        claim_queued_job(running.id, name_container_worker(running.id))
        lost = self.start("B", waited_seconds=700, job_runner=CELERY)

        with self.assertLogs("api.services.jobs.dead_jobs", level="WARNING"):
            mark_dead_jobs_interrupted()

        lost.refresh_from_db()
        running.refresh_from_db()
        self.assertEqual((lost.state, running.state), ("interrupted", "running"))

    def test_a_starting_celery_worker_leaves_container_jobs_alone(self):
        self.start("A", waited_seconds=300)
        self.assertEqual(dispatch_long_queued_jobs_again(), 0)
        self.publish.assert_not_called()


class RunJobCommandTests(ContainerJobsTestCase):
    """``manage.py run_job``, which is all a container does."""

    def setUp(self):
        super().setUp()
        # The command installs a handler for the whole process: this one is the test's.
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))

    def test_it_runs_the_job_under_a_name_of_its_own(self):
        job = self.start("A")
        call_command("run_job", str(job.id))
        job.refresh_from_db()
        self.assertEqual((job.state, job.claimed_by_worker), ("completed", f"container@{job.id}"))

    def test_a_job_that_was_cancelled_meanwhile_is_left_alone(self):
        job = self.start("A")
        ProcessJob.objects.filter(pk=job.pk).update(state="cancelled")
        call_command("run_job", str(job.id))
        job.refresh_from_db()
        self.assertEqual((job.state, job.claimed_by_worker), ("cancelled", ""))

    def test_a_stopped_container_asks_its_job_to_stop_at_the_next_page(self):
        mine, theirs = self.start("A"), self.start("B")
        for job in (mine, theirs):
            claim_queued_job(job.id, name_container_worker(job.id))
        stop_job_on_sigterm(name_container_worker(mine.id))

        with self.assertLogs("api.services.jobs.worker_events", level="WARNING"):
            signal.raise_signal(signal.SIGTERM)
            for thread in threading.enumerate():
                if thread is not threading.current_thread() and not thread.daemon:
                    thread.join(timeout=10)

        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual((mine.state, mine.cancel_requested), ("running", True))
        self.assertFalse(theirs.cancel_requested)


@override_settings(
    PROCESS_JOBS_INLINE=False, JOB_RUNNER="celery", LONG_JOB_RUNNER="container", MAX_ACTIVE_JOBS_PER_USER=1
)
class ContainerEndpointTests(MediaTransactionTestCase):
    """``POST /process`` with containers on, and with them off again."""

    def setUp(self):
        suras.seed_reference_data()
        delete_all_jobs()
        self.addCleanup(delete_all_jobs)
        self.client.force_login(default_user())

    def process_new_mushaf(self) -> dict:
        mushaf = _mushaf(pages=2)
        mushaf.name = str(mushaf.id)
        mushaf.save(update_fields=["name"])
        _add_templates(mushaf)
        response = self.client.post(
            f"/api/mushafs/{mushaf.id}/process", data=_params(), content_type="application/json"
        )
        self.assertEqual(response.status_code, 202, response.content)
        job: dict = response.json()
        return job

    def test_detection_goes_to_a_container(self):
        with mock.patch(ASK_WORKER, return_value=answer(202)) as ask_worker, mock.patch(PUBLISH) as publish:
            first, second = self.process_new_mushaf(), self.process_new_mushaf()
        self.assertEqual((first["state"], first["queue_position"], second["queue_position"]), ("queued", 0, 0))
        self.assertEqual(ask_worker.call_count, 2)
        publish.assert_not_called()

    @override_settings(LONG_JOB_RUNNER="")
    def test_an_emptied_setting_brings_it_back(self):
        with mock.patch(ASK_WORKER) as ask_worker, mock.patch(PUBLISH) as publish:
            job = self.process_new_mushaf()
        ask_worker.assert_not_called()
        publish.assert_called_once_with(args=[job["id"]], task_id=job["id"])
        self.assertFalse(ProcessJob.objects.get().runs_in_container)


class FreshConnectionTests(MediaTransactionTestCase):
    def test_the_next_query_opens_a_new_connection(self):
        bare_mushaf()
        before = connection.connection
        use_fresh_database_connection()
        self.assertEqual(ProcessJob.objects.count(), 0)
        self.assertIsNot(connection.connection, before)

    def test_a_job_outlives_a_connection_that_died_between_two_pages(self):
        job = create_job_row(bare_mushaf())
        claim_queued_job(job.id, "container@test")
        connection.connection.close()  # as a dropped tunnel leaves it: closed, and Django does not know

        use_fresh_database_connection()

        self.assertTrue(ProcessJob.objects.filter(pk=job.pk, state="running").exists())


class FreshConnectionInTransactionTests(MediaTestCase):
    def test_a_transaction_keeps_its_connection(self):
        mushaf = bare_mushaf()
        use_fresh_database_connection()
        self.assertTrue(type(mushaf).objects.filter(pk=mushaf.pk).exists())


class RunInContainerTests(MediaTestCase):
    def test_only_a_running_job_of_a_container_says_so(self):
        job = create_job_row(bare_mushaf())
        self.assertFalse(is_run_still_in_container(uuid.uuid4()))
        self.assertEqual(name_container_worker(job.id), f"container@{job.id}")
