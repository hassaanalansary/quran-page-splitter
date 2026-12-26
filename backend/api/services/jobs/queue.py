"""The queue: the jobs that wait for a worker slot of this server, first come, first served.

There is no queue table. The queue is the ``queued`` rows of ``ProcessJob`` in the
order they were requested, which is also the order their messages went to Redis.
Only a Celery worker has a queue behind it: a thread or the request itself starts a
job at once (``dispatch``). So does a container: a job sent to one is ``queued`` for the
seconds its machine takes to start, and is in no queue.
"""

from __future__ import annotations

from api.models import ProcessJob, ProcessJobStateChoices


def count_queued_jobs() -> int:
    """How many jobs are waiting for a worker of this server."""
    return ProcessJob.objects.filter(state=ProcessJobStateChoices.QUEUED, runs_in_container=False).count()


def count_jobs_ahead_in_queue(job: ProcessJob) -> int | None:
    """How many queued jobs were requested before this one: what the client shows as
    "2 ahead of you". None for a job that is not queued, which has no place in the queue.

    Running jobs are not counted. They are not ahead in the queue: they hold the
    slots the queue waits for. Nothing is ahead of a job that waits for its container.
    """
    if job.state != ProcessJobStateChoices.QUEUED:
        return None
    if job.runs_in_container:
        return 0
    return ProcessJob.objects.filter(
        state=ProcessJobStateChoices.QUEUED, runs_in_container=False, requested_at__lt=job.requested_at
    ).count()
