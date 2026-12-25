"""``export.zip``, the full data export (mushaf-export/v2), written page by page.

What a page's document says, and the format as a whole, is ``services.data_export``.
Two things are made with the writer here: the whole mushaf's stored copy
(``write_copy``), and one page on request (``build_data_zip_of_page``).
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from pathlib import Path
from typing import IO, Any

from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import Page
from api.services import mushaf as mushaf_service
from api.services.data_export import (
    README,
    Doc,
    ExportContext,
    LinePng,
    build_manifest,
    build_page_and_files,
    load_export_context,
    summarize_page_document,
)
from api.services.export import make_download_filename_stem
from api.services.exports.settings import read_settings_of_stored_line_pngs

#: JSON compresses tenfold; PNGs are compressed already, so they are only wrapped.
JSON_LEVEL, PNG_LEVEL = 6, 1


class DataZipWriter:
    """An ``export.zip`` being written: ``add_page`` for each page, then ``finish``,
    which adds the manifest — it sums up the pages, so it comes last."""

    def __init__(self, target: Path | IO[bytes], context: ExportContext, *, images: bool = True, maps: bool = True):
        self.context = context
        self.images = images
        self.maps = maps
        self.entries: list[Doc] = []
        self.archive = zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=JSON_LEVEL)
        self.archive.writestr("README.txt", README)

    def add_page(self, page: Page, line_pngs: dict[Any, LinePng] | None = None) -> None:
        """Write one page's document, line images and maps. ``line_pngs`` as in
        ``data_export.build_page_and_files``: left out, the stored images are read."""
        document, files = build_page_and_files(
            self.context, page, images=self.images, maps=self.maps, line_pngs=line_pngs
        )
        name = f"pages/page-{page.page_number:04d}.json"
        self.archive.writestr(name, json.dumps(document, ensure_ascii=False, separators=(",", ":")))
        for path, data in files:
            self.archive.writestr(path, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=PNG_LEVEL)
        self.entries.append(summarize_page_document(document, name))

    def finish(self) -> None:
        manifest = build_manifest(self.context, self.entries, images=self.images, maps=self.maps)
        self.archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        self.archive.close()


def build_data_zip_of_page(
    mushaf_id: uuid.UUID, *, user: User | None, page_number: int, images: bool = True, maps: bool = True
) -> tuple[str, bytes]:
    """One page's ``export.zip`` and its filename, with the page's stored line images."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    page = Page.objects.filter(mushaf=mushaf, page_number=page_number).first()
    if page is None:
        raise HttpError(404, i18n.t("page_not_found", page=page_number))
    buffer = io.BytesIO()
    context = load_export_context(mushaf, read_settings_of_stored_line_pngs(mushaf))
    writer = DataZipWriter(buffer, context, images=images, maps=maps)
    writer.add_page(page)
    writer.finish()
    return f"{make_download_filename_stem(mushaf.name)}-p{page_number:04d}-export.zip", buffer.getvalue()
