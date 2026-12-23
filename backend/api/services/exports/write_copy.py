"""Writes the two zips of one export copy, ``lines.zip`` and ``export.zip``, a page at a
time, in a folder of the job's own. ``copies.save_export_copy`` stores them when done."""

from __future__ import annotations

import zipfile
from pathlib import Path

from api.models import Mushaf, Page
from api.services.data_export import describe_line_png, load_export_context
from api.services.exports.data_zip import DataZipWriter
from api.services.exports.render_page import RenderedLine
from api.services.exports.settings import ExportSettings


class ExportCopyWriter:
    """Both zips being written. Each page is cut once (``render_page``) and goes into
    both, so the two always hold the same images."""

    def __init__(self, folder: Path, mushaf: Mushaf, settings: ExportSettings) -> None:
        self.lines_zip_path = folder / "lines.zip"
        self.data_zip_path = folder / "export.zip"
        self.page_count = 0
        # Already-compressed PNGs: storing them is much faster and no bigger.
        self.lines_zip = zipfile.ZipFile(self.lines_zip_path, "w", zipfile.ZIP_STORED)
        self.data_zip = DataZipWriter(self.data_zip_path, load_export_context(mushaf, settings))

    def add_page(self, page: Page, rendered: list[RenderedLine]) -> None:
        for item in rendered:
            name = f"page-{page.page_number:04d}/line-{item.line.line_number:02d}.png"
            self.lines_zip.writestr(name, item.png)
        self.data_zip.add_page(
            page,
            {
                item.line.pk: describe_line_png(item.png, trim_top=item.trim_top, trim_bottom=item.trim_bottom)
                for item in rendered
            },
        )
        self.page_count += 1

    def finish(self) -> None:
        self.lines_zip.close()
        self.data_zip.finish()
