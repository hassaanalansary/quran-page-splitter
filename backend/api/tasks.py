"""The Celery tasks: run a job, and draw pages of a PDF. And look after the jobs and the
drawings whose container is late.

A message carries ids and nothing else. The row carries the rest, and the row is also the
result, so no result backend is configured.
"""

from __future__ import annotations

import uuid
from typing import Any

from celery import shared_task

from api.services.jobs.execution import execute_job
from api.services.jobs.late_containers import give_late_jobs_to_celery
from api.services.page_images.drawing import draw_for_one_turn
from api.services.page_images.lost_drawings import give_silent_drawing_to_celery

#: The tasks' names on the wire. They are fixed here, so moving this module never
#: strands a message that is already in the queue.
RUN_JOB_TASK_NAME = "api.run_job"
RESCUE_LATE_JOBS_TASK_NAME = "api.rescue_late_jobs"
DRAW_PAGES_TASK_NAME = "api.draw_pages"
RESCUE_LATE_DRAWING_TASK_NAME = "api.rescue_late_drawing"


@shared_task(bind=True, name=RUN_JOB_TASK_NAME)
def run_job_task(self: Any, job_id: str) -> None:
    execute_job(uuid.UUID(job_id), worker_name=self.request.hostname)


@shared_task(name=RESCUE_LATE_JOBS_TASK_NAME)
def rescue_late_jobs_task() -> None:
    """Sent with every job that goes to a container, to arrive when that must have started."""
    give_late_jobs_to_celery()


@shared_task(bind=True, name=DRAW_PAGES_TASK_NAME)
def draw_pages_task(self: Any, source_pdf_id: str, drawing_id: str) -> None:
    """One turn, and then to the end of the queue, behind the jobs that came meanwhile."""
    if draw_for_one_turn(uuid.UUID(source_pdf_id), uuid.UUID(drawing_id)):
        self.apply_async(args=[source_pdf_id, drawing_id])


@shared_task(name=RESCUE_LATE_DRAWING_TASK_NAME)
def rescue_late_drawing_task(drawing_id: str) -> None:
    """The same for a drawing that goes to a container."""
    give_silent_drawing_to_celery(uuid.UUID(drawing_id))
