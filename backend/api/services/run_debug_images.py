"""The pictures of a page that detection could not read.

When a run stops because it found the wrong number of lines on a page, the engine writes
one PNG per line it did find, and the Process step shows them. They are stored under
``run_debug/<run>/``, where ``<run>`` is the name of the run's log. That name starts with
the time of the run, so sorting the names sorts the runs.

They are far heavier than the logs, and only of interest for a recent run, so each run
deletes those of the oldest ones.
"""

from __future__ import annotations

import logging
from pathlib import Path

from api.services.files.stored_files import get_file_storage, save_stored_files
from api.services.media_urls import build_media_url
from api.services.run_logs import choose_log_retention

logger = logging.getLogger(__name__)

FOLDER = "run_debug"


def store_debug_images_of_stop(stop: dict, *, written_under: Path, run_name: str) -> None:
    """Store the PNGs the engine wrote for the page it stopped on, and put their URLs in
    ``stop`` as ``debug_images``, in place of the engine's own paths. ``written_under`` is
    the folder the engine was given."""
    paths = stop.pop("line_debug_outputs", None) or []
    names = [f"{FOLDER}/{run_name}/{Path(path).relative_to(written_under).as_posix()}" for path in paths]
    try:
        save_stored_files((name, Path(path).read_bytes()) for name, path in zip(names, paths, strict=True))
    except Exception:
        # The pages this run saved matter more than pictures of the one it did not.
        logger.exception("Could not store the debug images of run %s", run_name)
        names = []
    stop["debug_images"] = [build_media_url(name) for name in names]


def delete_old_debug_images(keep: int | None = None) -> int:
    """Delete the pictures of all but the newest ``keep`` runs that have any. Returns how
    many runs lost theirs. Pictures that cannot be deleted never fail the run that asked."""
    keep = choose_log_retention(keep)
    if keep < 0:
        return 0
    storage = get_file_storage()
    try:
        files_by_run: dict[str, list[str]] = {}
        for stored in storage.list_files(FOLDER):
            files_by_run.setdefault(stored.name.split("/")[1], []).append(stored.name)
        old_runs = sorted(files_by_run, reverse=True)[keep:]
        storage.delete_files(name for run in old_runs for name in files_by_run[run])
    except Exception:
        logger.exception("Could not delete old debug images")
        return 0
    if old_runs:
        logger.info("Deleted the debug images of %d old run(s)", len(old_runs))
    return len(old_runs)
