"""The logs of runs that ended in a container.

A run writes its log to the disk of its own machine, and the app shows it from there while
it grows (``run_logs``). A container's disk is gone when the container is. So a container
puts the log in the storage when its run ends, and there it is found from then on::

    in the container   logs/runs/20261229-101500-3f2a1c.log
    in the storage     run_logs/20261229-101500-3f2a1c.log

``STORE_RUN_LOGS`` turns the storing on. The container's start script sets it.
"""

from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings

from api.models import ProcessingRun
from api.services.files.local_copies import get_local_path
from api.services.files.stored_files import get_file_storage, read_stored_file, save_stored_file
from api.services.run_logs import RUNS_SUBDIR, choose_log_retention

logger = logging.getLogger(__name__)

FOLDER = "run_logs"


def name_stored_log(log_path: str) -> str:
    """``log_path`` is what the run's row holds: ``runs/<name>.log``."""
    return f"{FOLDER}/{Path(log_path).name}"


def store_run_log(log_path: str, path: Path) -> None:
    """Put a log where the app finds it once this machine is gone. A log that cannot be
    stored never fails its run."""
    if not settings.STORE_RUN_LOGS:
        return
    try:
        save_stored_file(name_stored_log(log_path), path.read_bytes())
        delete_old_stored_logs()
    except Exception:
        logger.exception("Could not store the log %s", log_path)


def fetch_log_to_go_on_with(log_path: str, path: Path) -> None:
    """Bring back what an earlier container wrote, so that the run's log stays one log.
    There is none when that container was killed."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(read_stored_file(name_stored_log(log_path)) or b"")
    except Exception:
        logger.exception("Could not read the log %s back", log_path)


def find_stored_log(log_path: str) -> Path | None:
    """A copy on this machine of a stored log. Only for a run that has ended: until then
    the log may still grow, and a copy here would not."""
    try:
        return get_local_path(name_stored_log(log_path))
    except FileNotFoundError:
        return None


def delete_old_stored_logs(keep: int | None = None) -> int:
    """Delete all but the newest ``keep`` stored logs, and the runs' pointers to them.
    Returns how many. The names start with the time, so sorting them sorts the logs."""
    keep = choose_log_retention(keep)
    if keep < 0:
        return 0
    storage = get_file_storage()
    old_logs = sorted((stored.name for stored in storage.list_files(FOLDER)), reverse=True)[keep:]
    storage.delete_files(old_logs)
    ProcessingRun.objects.filter(log_path__in=[f"{RUNS_SUBDIR}/{Path(name).name}" for name in old_logs]).update(
        log_path=""
    )
    return len(old_logs)
