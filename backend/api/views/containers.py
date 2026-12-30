"""What the containers on Cloudflare tell this server, passed on by the jobs Worker.

::

    once a minute     ─▶ the Worker ─▶ GET  /api/containers/jobs/<id>/at-work
                                       GET  /api/containers/drawings/<id>/at-work
                                          answer: let it work, or stop it
    a container ends  ─▶ the Worker ─▶ POST /api/containers/jobs/<id>/ended
                                       POST /api/containers/drawings/<id>/ended
                                          answer: start another one, or not
    a page is drawn   ─▶ the Worker ─▶ POST /api/containers/drawings/<id>/reports

Only the Worker may call these: it shows the token that this server shows it
(``JOBS_WORKER_TOKEN``). What a job's container has to say while it works, it writes to the
database itself.
"""

from __future__ import annotations

import hmac
import logging
import uuid

from django.conf import settings
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.security import HttpBearer

from api.services.jobs.container_endings import decide_if_job_gets_another_container
from api.services.jobs.silent_containers import is_drawing_container_at_work, is_job_container_at_work
from api.services.page_images.container_drawing import (
    DrawingNotWantedError,
    DrawnPage,
    end_reported_drawing,
    find_reported_drawing,
    list_pages_drawn_before,
    record_drawn_page,
)
from api.services.page_images.lost_drawings import decide_if_drawing_gets_another_container

logger = logging.getLogger(__name__)


class JobsWorkerAuth(HttpBearer):
    def authenticate(self, request: HttpRequest, token: str) -> str | None:
        """An empty setting lets nobody in."""
        expected = settings.JOBS_WORKER_TOKEN
        if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
            return None
        return "jobs-worker"


router = Router(tags=["Containers"], auth=JobsWorkerAuth())


class ContainerEndIn(Schema):
    #: How many containers of this job or drawing ended by themselves, this one included.
    failures: int
    #: For the log only.
    reason: str = ""


class ContainerEndOut(Schema):
    start_again: bool


class ContainerAtWorkOut(Schema):
    at_work: bool


class DrawingReportIn(Schema):
    """One of these at a time: see ``page_drawer.reports``."""

    started: bool = False
    page_count: int | None = None
    drawn_page: int | None = None
    width: int = 0
    height: int = 0
    finished: bool = False
    error: str = ""


class DrawingReportOut(Schema):
    #: Only after a page count: what another container drew before.
    drawn_pages: list[int]


@router.get("/jobs/{uuid:job_id}/at-work", response=ContainerAtWorkOut)
def tell_if_job_container_is_at_work(request: HttpRequest, job_id: uuid.UUID) -> ContainerAtWorkOut:
    return ContainerAtWorkOut(at_work=is_job_container_at_work(job_id))


@router.get("/drawings/{uuid:drawing_id}/at-work", response=ContainerAtWorkOut)
def tell_if_drawing_container_is_at_work(request: HttpRequest, drawing_id: uuid.UUID) -> ContainerAtWorkOut:
    return ContainerAtWorkOut(at_work=is_drawing_container_at_work(drawing_id))


@router.post("/jobs/{uuid:job_id}/ended", response=ContainerEndOut)
def note_end_of_job_container(request: HttpRequest, job_id: uuid.UUID, data: ContainerEndIn) -> ContainerEndOut:
    logger.info("The container of job %s ended: %s", job_id, data.reason)
    return ContainerEndOut(start_again=decide_if_job_gets_another_container(job_id, failures=data.failures))


@router.post("/drawings/{uuid:drawing_id}/ended", response=ContainerEndOut)
def note_end_of_drawing_container(request: HttpRequest, drawing_id: uuid.UUID, data: ContainerEndIn) -> ContainerEndOut:
    logger.info("The container of drawing %s ended: %s", drawing_id, data.reason)
    return ContainerEndOut(start_again=decide_if_drawing_gets_another_container(drawing_id, failures=data.failures))


@router.post("/drawings/{uuid:drawing_id}/reports", response={200: DrawingReportOut, 410: None})
def take_report_of_drawing(
    request: HttpRequest, drawing_id: uuid.UUID, data: DrawingReportIn
) -> tuple[int, DrawingReportOut | None]:
    """410 makes the container stop: the PDF was deleted, or somebody else draws it now."""
    try:
        if data.page_count is not None:
            return 200, DrawingReportOut(drawn_pages=list_pages_drawn_before(drawing_id))
        if data.drawn_page is not None:
            record_drawn_page(drawing_id, DrawnPage(data.drawn_page, data.width, data.height))
        elif data.finished or data.error:
            end_reported_drawing(drawing_id, problem=data.error)
        else:
            find_reported_drawing(drawing_id)
    except DrawingNotWantedError:
        return 410, None
    return 200, DrawingReportOut(drawn_pages=[])
