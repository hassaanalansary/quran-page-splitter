"""Which running jobs are in a container: read from the name of the worker that claimed them.

``ProcessJob.runs_in_container`` says where a job was *sent*, which is what the limits
count. The worker's name says who *has* it.
"""

from __future__ import annotations

import uuid

from api.models import ProcessJob, ProcessJobStateChoices

CONTAINER_WORKER_PREFIX = "container@"


def name_container_worker(job_id: uuid.UUID) -> str:
    """The worker name of a job's container: ``container@<job id>``. A container has one
    job, so the job names it. Its host name would not do: it need not be unique, and a
    stopping container flags the jobs of its own name."""
    return f"{CONTAINER_WORKER_PREFIX}{job_id}"


def find_job_running_in_its_container(job_id: uuid.UUID) -> ProcessJob | None:
    return (
        ProcessJob.objects.select_related("run")
        .filter(pk=job_id, state=ProcessJobStateChoices.RUNNING, claimed_by_worker=name_container_worker(job_id))
        .first()
    )


def is_run_still_in_container(run_id: uuid.UUID) -> bool:
    """Whether a processing run is going on in a container now. Its log is then still on
    the container's disk."""
    return ProcessJob.objects.filter(
        run_id=run_id,
        state=ProcessJobStateChoices.RUNNING,
        claimed_by_worker__startswith=CONTAINER_WORKER_PREFIX,
    ).exists()
