"""PDFs that nobody made a mushaf of.

A person may close the page in the middle of an upload, or after it. Such a PDF stays for a
day, to go on from. Then it is deleted, the next time somebody uploads another.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef
from django.utils import timezone

from api.models import Mushaf, SourcePdf
from api.services.files.stored_files import get_file_storage, get_multipart_storage
from api.services.page_images.kept_images import name_folder_of_images

logger = logging.getLogger(__name__)

KEPT_FOR = timedelta(days=1)


def delete_abandoned_pdfs() -> int:
    """Returns how many. Never stops the upload that called it."""
    mushafs = Mushaf.objects.filter(pdf_sha256=OuterRef("sha256"))
    abandoned = SourcePdf.objects.filter(~Exists(mushafs), updated_at__lt=timezone.now() - KEPT_FOR)
    deleted = 0
    for source_pdf in abandoned:
        try:
            delete_pdf(source_pdf)
        except Exception:
            logger.exception("The abandoned PDF %s could not be deleted", source_pdf.sha256)
        else:
            deleted += 1
    return deleted


def delete_pdf(source_pdf: SourcePdf) -> None:
    name = source_pdf.file.name or ""
    if source_pdf.upload_id and settings.UPLOAD_PDFS_STRAIGHT_TO_R2:
        get_multipart_storage().give_up_upload(name, source_pdf.upload_id)
    source_pdf.delete()
    storage = get_file_storage()
    images = [stored.name for stored in storage.list_files(name_folder_of_images(source_pdf.sha256))]
    storage.delete_files([name, *images])
