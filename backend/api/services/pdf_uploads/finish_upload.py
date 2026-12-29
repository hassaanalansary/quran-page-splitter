"""The parts into a PDF that mushafs can use.

The browser said what the file is, and it is checked here: the hash is the name under which
everyone who uploads the same PDF will share it.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from django.db import transaction
from ninja.errors import HttpError

from api import i18n
from api.models import SourcePdf
from api.services.files.local_copies import forget_local_copy, get_local_path
from api.services.files.stored_files import get_multipart_storage
from api.services.page_images.source_pdfs import find_stored_pdf
from api.services.pdf_uploads.start_upload import measure_parts
from page_drawer.drawing import count_pages_of_usable_pdf
from page_drawer.unusable_pdf import UnusablePdfError

logger = logging.getLogger(__name__)

#: What the user is told about a PDF that can't be used.
MESSAGES = {
    UnusablePdfError.WRONG_FILE: "pdf_upload_damaged",
    UnusablePdfError.NOT_A_PDF: "pdf_not_a_pdf",
    UnusablePdfError.NEEDS_PASSWORD: "pdf_needs_password",
    UnusablePdfError.NO_PAGES: "pdf_no_pages",
}


def finish_pdf_upload(sha256: str) -> SourcePdf:
    """The checked and counted PDF. It takes some seconds, for the copy to this machine.

    409 while parts are missing, or when nothing was uploaded; 400 for a file that is not a
    PDF with pages to draw, which is then deleted.
    """
    stored = find_stored_pdf(sha256)
    if stored is not None:
        return stored
    with transaction.atomic():
        # Locked, so that of two requests for the same file the second waits, and then
        # finds the work done.
        source_pdf = SourcePdf.objects.select_for_update().filter(sha256=sha256).first()
        if source_pdf is None:
            raise HttpError(409, i18n.t("pdf_upload_incomplete"))
        if source_pdf.page_count is not None:
            return source_pdf
        join_uploaded_parts(source_pdf)
        try:
            source_pdf.page_count = check_and_count_pages(source_pdf)
        except UnusablePdfError as error:
            unusable = error
        else:
            source_pdf.upload_id = ""
            source_pdf.save()
            return source_pdf
        delete_unusable_pdf(source_pdf)
    # Raised after the transaction, which would otherwise bring the row back.
    raise HttpError(400, i18n.t(MESSAGES[unusable.code])) from unusable


def join_uploaded_parts(source_pdf: SourcePdf) -> None:
    storage = get_multipart_storage()
    name = source_pdf.file.name or ""
    arrived = storage.list_uploaded_parts(name, source_pdf.upload_id)
    if arrived is None and storage.exists(name):
        return  # an earlier request joined them, and was cut off before it could say so
    if arrived != measure_parts(source_pdf.size_bytes):
        raise HttpError(409, i18n.t("pdf_upload_incomplete"))
    storage.finish_upload(name, source_pdf.upload_id)


def check_and_count_pages(source_pdf: SourcePdf) -> int:
    path = get_local_path(source_pdf.file.name)
    if hash_file(path) != source_pdf.sha256:
        raise UnusablePdfError(UnusablePdfError.WRONG_FILE)
    return count_pages_of_usable_pdf(path)


def hash_file(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def delete_unusable_pdf(source_pdf: SourcePdf) -> None:
    logger.warning("The uploaded PDF %s can't be used; deleting it", source_pdf.sha256)
    name = source_pdf.file.name or ""
    source_pdf.delete()
    get_multipart_storage().delete(name)
    forget_local_copy(name)
