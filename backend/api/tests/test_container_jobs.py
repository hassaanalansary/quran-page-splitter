"""Tests for jobs that run in Cloudflare Containers: how one is sent, what happens when
none can be started, and how they are counted apart from the jobs of this server.

No container runs here. The call to the jobs Worker is replaced, so a job stays ``queued``
until a test claims it, as its container would.
"""

import signal
import uuid
from datetime import timedelta
from unittest import mock

import requests
from django.core.management import call_command
from django.db import OperationalError as DatabaseLostError
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from kombu.exceptions import OperationalError
from ninja.errors import HttpError

from api.models import ProcessJob, ProcessJobKindChoices
from api.services.jobs.admission import refuse_if_queue_is_full, refuse_if_user_has_too_many_jobs
from api.services.jobs.claiming import claim_queued_job
from api.services.jobs.container_jobs import name_container_worker
from api.services.jobs.container_stop import StopRequest, leave_job_if_container_must_stop
from api.services.jobs.dead_jobs import mark_dead_jobs_interrupted
from api.services.jobs.dispatch import CELERY, CONTAINER, INLINE, choose_long_job_runner, dispatch_job
from api.services.jobs.fresh_connection import use_fresh_database_connection
from api.services.jobs.late_containers import give_late_jobs_to_celery
from api.services.jobs.queries import find_active_job_of_mushaf
from api.services.jobs.queue import count_jobs_ahead_in_queue, count_queued_jobs
from api.services.jobs.worker_events import dispatch_long_queued_jobs_again
from api.tasks import rescue_late_jobs_task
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
ASK_WORKER = "api.services.jobs_worker.requests.post"
#: The message that looks after a late container.
RESCUE = "api.tasks.rescue_late_jobs_task.apply_async"
DISPATCH_LOG = "api.services.jobs.container_dispatch"
LATE_LOG = "api.services.jobs.late_containers"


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
        for name, target in (("ask_worker", ASK_WORKER), ("publish", PUBLISH), ("rescue", RESCUE)):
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


@override_settings(JOB_QUEUE_TIMEOUT_SECONDS=600, CONTAINER_START_TIMEOUT_SECONDS=30)
class LateContainerTests(ContainerJobsTestCase):
    """A container that did not claim its job after 30 seconds is given up."""

    def start_and_wait(self, name: str, seconds: int, **options) -> ProcessJob:
        job = self.start(name, waited_seconds=seconds, **options)
        ProcessJob.objects.filter(pk=job.pk, runs_in_container=True).update(
            dispatched_at=timezone.now() - timedelta(seconds=seconds)
        )
        return job

    def test_somebody_looks_after_it_when_the_time_is_up(self):
        self.start("A")
        self.rescue.assert_called_once_with(countdown=31)

    def test_a_job_goes_on_when_nobody_can_look_after_it(self):
        self.rescue.side_effect = OperationalError("no redis")
        with self.assertLogs(LATE_LOG, level="ERROR"):
            self.assertEqual(self.start("A").state, "queued")

    def test_celery_takes_the_late_job_only(self):
        self.start_and_wait("A", 20)
        late = self.start_and_wait("B", 40)
        with self.assertLogs(LATE_LOG, level="WARNING"):
            rescue_late_jobs_task()
        late.refresh_from_db()
        self.assertEqual((late.state, late.runs_in_container), ("queued", False))
        self.publish.assert_called_once_with(args=[str(late.id)], task_id=str(late.id))

    def test_a_poll_does_it_too(self):
        late = self.start_and_wait("A", 40)
        with self.assertLogs(LATE_LOG, level="WARNING"):
            found = find_active_job_of_mushaf(late.mushaf_id)
        self.assertEqual((found.state, found.runs_in_container), ("queued", False))

    def test_a_container_that_comes_after_all_finds_nothing_to_do(self):
        late = self.start_and_wait("A", 40)
        with self.assertLogs(LATE_LOG, level="WARNING"):
            give_late_jobs_to_celery()
        self.assertIsNotNone(claim_queued_job(late.id, "celery@droplet"))
        self.assertIsNone(claim_queued_job(late.id, name_container_worker(late.id)))

    def test_a_job_that_cannot_be_sent_is_tried_again_later(self):
        late = self.start_and_wait("A", 40)
        self.publish.side_effect = OperationalError("no redis")
        with self.assertLogs(LATE_LOG, level="ERROR"):
            self.assertEqual(give_late_jobs_to_celery(), 0)
        late.refresh_from_db()
        self.assertEqual((late.state, late.runs_in_container), ("queued", True))

    def test_the_time_it_waited_for_its_container_is_not_held_against_it(self):
        """This server has a free slot, but the job was only just given to it."""
        late = self.start_and_wait("A", 700)
        with self.assertLogs(LATE_LOG, level="WARNING"):
            give_late_jobs_to_celery()
        self.assertEqual(mark_dead_jobs_interrupted(), 0)
        late.refresh_from_db()
        self.assertEqual(late.state, "queued")

    def test_a_running_container_takes_no_slot_of_this_server(self):
        """The one slot here is free, so a job that waited this long for it was lost."""
        running = self.start_and_wait("A", 700)
        claim_queued_job(running.id, name_container_worker(running.id))
        lost = self.start_and_wait("B", 700, job_runner=CELERY)

        with self.assertLogs("api.services.jobs.dead_jobs", level="WARNING"):
            mark_dead_jobs_interrupted()

        lost.refresh_from_db()
        running.refresh_from_db()
        self.assertEqual((lost.state, running.state), ("interrupted", "running"))

    def test_a_starting_celery_worker_leaves_a_job_to_its_container(self):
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

    def test_a_stopped_container_leaves_its_job_as_it_is(self):
        self.addCleanup(setattr, StopRequest, "was_received", False)
        job = self.start("A")

        def be_stopped_between_two_pages(job: ProcessJob) -> None:
            signal.raise_signal(signal.SIGTERM)
            leave_job_if_container_must_stop()

        self.runner_of_mushaf[job.mushaf_id] = be_stopped_between_two_pages
        with self.assertLogs("api.services.jobs.container_stop", "WARNING"), self.assertRaises(SystemExit) as end:
            call_command("run_job", str(job.id))

        job.refresh_from_db()
        self.assertEqual((end.exception.code, job.state, job.cancel_requested), (75, "running", False))

    def test_a_lost_database_ends_the_container_and_not_the_job(self):
        job = self.start("A")
        self.runner_of_mushaf[job.mushaf_id] = mock.Mock(side_effect=DatabaseLostError("the tunnel dropped"))
        with self.assertRaises(DatabaseLostError):
            call_command("run_job", str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.state, "running")

    def test_any_other_error_is_the_jobs_own(self):
        job = self.start("A")
        self.runner_of_mushaf[job.mushaf_id] = mock.Mock(side_effect=ValueError("a bad template"))
        with self.assertLogs("api.services.jobs.execution", "ERROR"):
            call_command("run_job", str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.state, "error")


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
        with (
            mock.patch(ASK_WORKER, return_value=answer(202)) as ask_worker,
            mock.patch(PUBLISH) as publish,
            mock.patch(RESCUE),
        ):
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


class ContainerWorkerNameTests(SimpleTestCase):
    def test_the_job_names_its_container(self):
        job_id = uuid.uuid4()
        self.assertEqual(name_container_worker(job_id), f"container@{job_id}")
