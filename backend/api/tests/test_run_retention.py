"""Retention sweeps for per-run artefacts.

A whole-mushaf run writes megabytes of log, and a run that fails line detection
writes a PNG per line. Both accumulate silently, so each run prunes what came
before it.
"""

import os
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase

from api.models import ProcessingRun
from api.services.files.stored_files import get_file_storage, read_stored_file, save_stored_file
from api.services.run_debug_images import delete_old_debug_images, store_debug_images_of_stop
from api.services.run_logs import delete_old_run_logs
from api.tests.helpers import MediaTestCase, bare_mushaf
from config.storages.disk import DiskStorage


def _aged(path: Path, order: int) -> Path:
    """Stamp a distinct mtime so "oldest" is unambiguous."""
    os.utime(path, (1_700_000_000 + order, 1_700_000_000 + order))
    return path


class DebugImageRetentionTests(MediaTestCase):
    def setUp(self):
        for hour in range(5):
            save_stored_file(f"run_debug/20260101-{hour:02d}0000-abcdef/line_detection_debug/line_01.png", b"png")

    def list_runs_with_images(self) -> list[str]:
        return sorted({stored.name.split("/")[1] for stored in get_file_storage().list_files("run_debug")})

    def test_keeps_the_images_of_the_newest_runs(self):
        self.assertEqual(delete_old_debug_images(keep=2), 3)
        self.assertEqual(self.list_runs_with_images(), ["20260101-030000-abcdef", "20260101-040000-abcdef"])

    def test_nothing_stored_is_not_an_error(self):
        self.assertEqual(delete_old_debug_images(keep=0), 5)
        self.assertEqual(delete_old_debug_images(keep=0), 0)

    def test_a_storage_that_does_not_answer_never_fails_the_run(self):
        with (
            mock.patch.object(DiskStorage, "list_files", side_effect=OSError("no answer")),
            self.assertLogs("api.services.run_debug_images", "ERROR"),
        ):
            self.assertEqual(delete_old_debug_images(keep=1), 0)

    def test_the_images_of_a_stop_are_stored_and_named_by_their_urls(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "line_detection_debug" / "page_0001_1" / "line_01.png"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"a line")
            stop = {"page_index": 1, "line_debug_outputs": [str(path)]}
            store_debug_images_of_stop(stop, written_under=Path(folder), run_name="20260102-000000-abcdef")
        name = "run_debug/20260102-000000-abcdef/line_detection_debug/page_0001_1/line_01.png"
        self.assertEqual(stop, {"page_index": 1, "debug_images": [f"/media/{name}"]})
        self.assertEqual(read_stored_file(name), b"a line")


class PruneRunLogsTests(TestCase):
    def test_clears_log_path_on_rows_whose_file_was_deleted(self):
        """A row keeping a path to a deleted file would offer a dead link."""
        mushaf = bare_mushaf("Retention")

        with tempfile.TemporaryDirectory() as raw:
            runs_dir = Path(raw)
            runs: list[ProcessingRun] = []
            for order in range(3):
                path = runs_dir / f"run{order}.log"
                path.write_text("trace", encoding="utf-8")
                _aged(path, order)
                runs.append(
                    ProcessingRun.objects.create(
                        mushaf=mushaf,
                        settings={},
                        page_range_start=1,
                        page_range_end=1,
                        status="completed",
                        log_path=f"{runs_dir.name}/run{order}.log",
                    )
                )

            removed = delete_old_run_logs(runs_dir, keep=1)

            self.assertEqual(removed, 2)
            self.assertEqual([p.name for p in runs_dir.glob("*.log")], ["run2.log"])
            # The two pruned rows survive — only their pointer is gone.
            self.assertEqual(
                [ProcessingRun.objects.get(pk=run.pk).log_path for run in runs],
                ["", "", f"{runs_dir.name}/run2.log"],
            )
