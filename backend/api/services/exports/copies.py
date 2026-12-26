"""The stored export copies of a mushaf: saved by the export job, listed on the Export tab
and in the gallery, and found for a download.

A copy is a row (``MushafExport``) and two files in the ``exports`` storage: Cloudflare R2
in production, the media folder anywhere else.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from django.core.files import File
from django.db import transaction
from django.db.models.fields.files import FieldFile
from django.utils import timezone
from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import Mushaf, MushafExport
from api.services.export import make_download_filename_stem
from api.services.exports.settings import ExportSettings
from api.services.exports.write_copy import ExportCopyWriter
from api.services.jobs.fresh_connection import use_fresh_database_connection

logger = logging.getLogger(__name__)

#: How much of the mushaf's name goes into a file name. An Arabic letter takes two bytes,
#: and most file systems stop at 255 bytes a name.
MAX_NAME_CHARACTERS = 80


def save_export_copy(
    mushaf: Mushaf,
    settings: ExportSettings,
    writer: ExportCopyWriter,
    *,
    folder: str,
    source_version: str,
    requested_by: User | None,
    replace: bool,
) -> None:
    """Store the finished zips as the mushaf's copy for ``settings``.

    The files go up first, then the row changes, then the replaced copy's files go: at
    every moment the row points at two files that are there. ``folder`` is the export's
    own, so the new files never take the names of the old ones. With ``replace`` off, a
    copy that appeared meanwhile is kept and this one is dropped.
    """
    copy = MushafExport(
        mushaf=mushaf,
        line_png_size=settings.line_png_size,
        line_png_dpi=settings.line_png_dpi,
        page_count=writer.page_count,
        requested_by=requested_by,
        source_version=source_version,
    )
    # A browser names a download after the last part of its URL, so the file is stored
    # under the name it should have on the visitor's disk.
    stem = make_download_filename_stem(mushaf.name)[:MAX_NAME_CHARACTERS]
    stem = f"{folder}/{stem}-{settings.line_png_size}-{settings.line_png_dpi}dpi"
    try:
        copy.lines_zip_bytes = store_zip(copy.lines_zip, f"{stem}-lines.zip", writer.lines_zip_path)
        copy.data_zip_bytes = store_zip(copy.data_zip, f"{stem}-export.zip", writer.data_zip_path)
        # Minutes may have passed with no query on this connection.
        use_fresh_database_connection()
        unused_copy = put_copy_in_place(copy, replace=replace)
    except BaseException:
        delete_files_of_copy(copy)
        raise
    if unused_copy is not None:
        delete_files_of_copy(unused_copy)


def store_zip(field: FieldFile, name: str, path: Path) -> int:
    """Send one zip to the storage and set its name on the copy. Returns its size."""
    with path.open("rb") as handle:
        field.save(name, File(handle), save=False)
    return path.stat().st_size


def put_copy_in_place(copy: MushafExport, *, replace: bool) -> MushafExport | None:
    """Make ``copy`` the mushaf's copy for its settings. Returns the one whose files are
    of no use now: the copy it replaced, or ``copy`` itself when one is there and
    ``replace`` is off."""
    with transaction.atomic():
        # The mushaf's row is held, so an owner's and a visitor's export that finish at
        # the same moment go one after the other. Raises when the mushaf is gone.
        Mushaf.objects.select_for_update(no_key=True).get(pk=copy.mushaf_id)
        existing = MushafExport.objects.filter(
            mushaf_id=copy.mushaf_id, line_png_size=copy.line_png_size, line_png_dpi=copy.line_png_dpi
        ).first()
        if existing is not None:
            if not replace:
                return copy
            MushafExport.objects.filter(pk=existing.pk).delete()
        copy.exported_at = timezone.now()
        copy.save(force_insert=True)
        return existing


def delete_export_copy(mushaf: Mushaf, copy_id: uuid.UUID) -> None:
    """Delete one of the mushaf's copies: its row, then its two files, so that no row is
    ever left pointing at a deleted file. 404 when it is not there, or no longer."""
    copy = MushafExport.objects.filter(mushaf=mushaf, pk=copy_id).first()
    # Counted, not assumed: an export that ended this moment may have replaced the copy.
    if copy is None or not MushafExport.objects.filter(pk=copy.pk).delete()[0]:
        raise HttpError(404, i18n.t("export_copy_gone"))
    delete_files_of_copy(copy)


def delete_files_of_copy(copy: MushafExport) -> None:
    """Delete a copy's two files. A file the storage would not delete is logged and left:
    it costs a little space, and is no reason to fail what has already succeeded."""
    for field in (copy.lines_zip, copy.data_zip):
        if not field.name:
            continue
        try:
            field.storage.delete(field.name)
        except Exception:
            logger.exception("Could not delete the export file %s", field.name)


def list_export_copies(mushaf: Mushaf) -> list[MushafExport]:
    """The mushaf's copies, the newest first."""
    return list(MushafExport.objects.filter(mushaf=mushaf).order_by("-exported_at"))


def find_export_copy(
    mushaf: Mushaf, *, line_png_size: str | None = None, line_png_dpi: int | None = None
) -> MushafExport:
    """The newest copy, of the size and resolution asked for when they are. 404 if none."""
    copies = MushafExport.objects.filter(mushaf=mushaf).order_by("-exported_at")
    if line_png_size is not None:
        copies = copies.filter(line_png_size=line_png_size)
    if line_png_dpi is not None:
        copies = copies.filter(line_png_dpi=line_png_dpi)
    copy = copies.first()
    if copy is None:
        raise HttpError(404, i18n.t("export_no_copy"))
    return copy
