"""The name a job's container claims it under.

``ProcessJob.runs_in_container`` says where a job was *sent*, which is what the limits
count. The worker's name says who *has* it.
"""

from __future__ import annotations

import uuid


def name_container_worker(job_id: uuid.UUID) -> str:
    """The worker name of a job's container: ``container@<job id>``. A container has one
    job, so the job names it. Its host name would not do: it need not be unique, and a
    stopping container flags the jobs of its own name."""
    return f"container@{job_id}"
