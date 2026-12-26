"""Files from the jobs that run in containers. No browser calls this.

``PUT /api/internal/job-files/<name>``, with the token both sides hold and the job's id.
Which names a job may write is in ``api.services.job_files.receive``.
"""

import secrets
import uuid
from typing import Annotated

from django.conf import settings
from django.http import HttpRequest
from ninja import Header, Router
from ninja.security import HttpBearer

from api.services.job_files.receive import store_job_file
from api.services.job_files.upload import JOB_ID_HEADER


class JobFilesToken(HttpBearer):
    """The token in ``JOB_FILES_TOKEN``. While the setting is empty nothing passes."""

    def authenticate(self, request: HttpRequest, token: str) -> bool:
        expected = settings.JOB_FILES_TOKEN
        return bool(expected) and secrets.compare_digest(token.encode(), expected.encode())


router = Router(auth=JobFilesToken())


@router.put("/job-files/{path:name}", response={204: None}, include_in_schema=False)
def receive_job_file(
    request: HttpRequest, name: str, job_id: Annotated[uuid.UUID, Header(alias=JOB_ID_HEADER)]
) -> tuple[int, None]:
    store_job_file(job_id, name, request)
    return 204, None
