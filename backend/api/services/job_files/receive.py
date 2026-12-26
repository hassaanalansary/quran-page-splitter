"""The server's end of an upload: takes one file from a job's container.

==============================================  ===========================================
What a job may write                            Where it goes
==============================================  ===========================================
``mushafs/<its mushaf>/…``                      the media folder
``run_debug/<its run>/…``                       the media folder
``runs/<its run>.log``                          the log folder
==============================================  ===========================================

The container is ours, but it is on the internet, so its token opens as little as possible:
one running job, and that job's own files.
"""

from __future__ import annotations

import uuid
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.files.storage import FileSystemStorage, Storage, default_storage
from django.core.files.uploadedfile import TemporaryUploadedFile
from django.http import HttpRequest
from ninja.errors import HttpError

from api.models import ProcessJob
from api.services import run_logs
from api.services.jobs.container_jobs import find_job_running_in_its_container
from api.services.processing import prune_run_debug

BYTES_PER_READ = 1024 * 1024


def store_job_file(job_id: uuid.UUID, name: str, request: HttpRequest) -> None:
    """Store the request's body as ``name``, over any file of that name."""
    job = find_job_running_in_its_container(job_id)
    if job is None:
        raise HttpError(409, "This job is not running in a container.")
    if not may_job_write(job, name):
        raise HttpError(403, f"Not a file of this job: {name}")
    with TemporaryUploadedFile(PurePosixPath(name).name, "application/octet-stream", 0, None) as received:
        receive_body(request, received)
        choose_storage(name).save(name, received)
    if is_run_log(name):
        prune_files_of_old_runs()


def may_job_write(job: ProcessJob, name: str) -> bool:
    if ".." in PurePosixPath(name).parts:
        return False
    if name.startswith(f"mushafs/{job.mushaf_id}/"):
        return True
    log_name = job.run.log_path if job.run else ""
    # Checked although the row names it: the container writes that row.
    if not is_run_log(log_name):
        return False
    return name == log_name or name.startswith(f"run_debug/{PurePosixPath(log_name).stem}/")


def receive_body(request: HttpRequest, received: TemporaryUploadedFile) -> None:
    """Write the body to a temporary file, piece by piece: a zip may be bigger than the
    memory. 400 when the connection broke half way, so the file there is stays."""
    size = 0
    while chunk := request.read(BYTES_PER_READ):
        received.write(chunk)
        size += len(chunk)
    if size != int(request.headers.get("Content-Length") or size):
        raise HttpError(400, "The file did not arrive whole.")
    received.size = size
    received.seek(0)


def choose_storage(name: str) -> Storage:
    if is_run_log(name):
        return FileSystemStorage(location=settings.LOG_DIR, allow_overwrite=True)
    return default_storage


def is_run_log(name: str) -> bool:
    return name.startswith(f"{run_logs.RUNS_SUBDIR}/")


def prune_files_of_old_runs() -> None:
    """What a run on this server does when it starts (``run_logs.allocate``). A run in a
    container finds only its own empty disk to prune, so the arrival of its log does it."""
    run_logs.prune(run_logs.runs_dir())
    debug_root = Path(settings.MEDIA_ROOT) / "run_debug"
    if debug_root.is_dir():
        prune_run_debug(debug_root)
