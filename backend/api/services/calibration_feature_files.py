"""A snapshot's blob descriptors, kept in a file beside its raster.

Every library build needs the descriptor of every confirmed blob: 24,640 of them on
373 line images when 26 pages were confirmed. Measuring them from each line's label
raster took most of a build's 6.5 seconds, and the in-memory cache (256 lines) could
not hold every confirmed line, so each build measured most of them again, and a
restart forgot them all.

A snapshot never changes, so neither do its descriptors. They are measured once,
saved as ``features-v<FEATURE_VERSION>.npz`` in the snapshot's own folder (beside
``labels.png``), and read back afterwards. A new ``FEATURE_VERSION`` names a new
file, so an old one is never read as current.

The file is a cache, never a source: one that is missing, torn or unreadable is
measured again, and one that can't be written changes nothing but the next build's
speed. A bundle carries only the snapshot's two PNGs, and its importer measures its own
descriptors the first time it needs them. A duplicate uses the source's snapshots, so it
has theirs.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections.abc import Iterable
from pathlib import PurePosixPath

import numpy as np

from api.models import CalibrationSnapshot
from api.services.files.local_copies import fetch_local_copies, get_local_path, keep_local_copy
from api.services.files.stored_files import save_stored_file
from core.word_boundary.examples import FEATURE_VERSION

logger = logging.getLogger(__name__)


def name_features_file(snapshot: CalibrationSnapshot) -> str:
    """The stored file of the snapshot's descriptors, in the folder of its raster."""
    return str(PurePosixPath(snapshot.labels.name or "").with_name(f"features-v{FEATURE_VERSION}.npz"))


def fetch_saved_features(snapshots: Iterable[CalibrationSnapshot]) -> None:
    """Have the files of many snapshots at hand, before they are read one by one."""
    fetch_local_copies([name_features_file(snapshot) for snapshot in snapshots])


def read_saved_features(snapshot: CalibrationSnapshot) -> dict[int, np.ndarray] | None:
    """The descriptors saved for the snapshot, by blob id, or None when there is no
    readable file."""
    try:
        with np.load(get_local_path(name_features_file(snapshot))) as stored:
            ids, vectors = stored["ids"], stored["vectors"]
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return None
    if len(ids) != len(vectors):
        return None
    return {int(ident): vectors[index] for index, ident in enumerate(ids)}


def save_features(snapshot: CalibrationSnapshot, found: dict[int, np.ndarray]) -> None:
    """Keep the snapshot's descriptors beside its raster.

    Compressed: a line's descriptors shrink about twelvefold (270 KB to some 23 KB),
    for about 0.15 s more per library build of 26 pages. Two requests measuring the same
    snapshot write the same bytes, and whichever lands last wins.
    """
    ids = np.fromiter(found, dtype=np.int64, count=len(found))
    vectors = np.stack(list(found.values())) if found else np.zeros((0, 0), dtype=np.float32)
    data = io.BytesIO()
    np.savez_compressed(data, ids=ids, vectors=vectors)
    name = name_features_file(snapshot)
    try:
        save_stored_file(name, data.getvalue())
        keep_local_copy(name, data.getvalue())
    except Exception:
        logger.warning("Could not save %s", name, exc_info=True)
