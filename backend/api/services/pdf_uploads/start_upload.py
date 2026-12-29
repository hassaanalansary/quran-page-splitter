"""The first question of an upload: what does the browser have to send?"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import SourcePdf
from api.services.files.stored_files import get_multipart_storage
from api.services.mushaf import refuse_if_name_is_taken
from api.services.page_images.source_pdfs import find_stored_pdf
from api.services.pdf_uploads.abandoned import delete_abandoned_pdfs

#: R2 takes parts of 5 MB at least, all but the last of the same size, and 10,000 at most.
PART_BYTES = 10 * 1024 * 1024
#: How long a link takes its part. When they run out, the browser asks again.
LINK_SECONDS = 60 * 60

STORED = "stored"
PARTS = "parts"
FORM = "form"


@dataclass(frozen=True)
class UploadPlan:
    #: ``stored``  nothing to send: the server has this file
    #: ``parts``   send ``part_urls`` to the storage
    #: ``form``    send the file to this server, with the form
    way: str
    part_bytes: int = 0
    #: Part number, from 1, to the link that takes it. Without those that have arrived.
    part_urls: dict[int, str] = field(default_factory=dict)


def plan_pdf_upload(*, user: User, mushaf_name: str, sha256: str, size_bytes: int) -> UploadPlan:
    """Asked before the upload, and again when it was interrupted or its links ran out: the
    same file continues the same upload, whoever sends it.

    409 when the user has a mushaf of this name, so that nobody waits for an upload only
    to be told so.
    """
    refuse_if_name_is_taken(user, mushaf_name)
    if size_bytes > settings.MAX_PDF_MB * 1024 * 1024:
        raise HttpError(400, i18n.t("pdf_too_big", max=settings.MAX_PDF_MB))
    delete_abandoned_pdfs()
    if find_stored_pdf(sha256) is not None:
        return UploadPlan(STORED)
    if not settings.UPLOAD_PDFS_STRAIGHT_TO_R2:
        return UploadPlan(FORM)
    return plan_parts_to_send(sha256, size_bytes)


def plan_parts_to_send(sha256: str, size_bytes: int) -> UploadPlan:
    storage = get_multipart_storage()
    name = name_pdf(sha256)
    with transaction.atomic():
        SourcePdf.objects.get_or_create(sha256=sha256, defaults={"file": name, "size_bytes": size_bytes})
        # Locked, because another request may be finishing this same file right now.
        source_pdf = SourcePdf.objects.select_for_update().get(sha256=sha256)
        if source_pdf.page_count is not None and storage.exists(name):
            return UploadPlan(STORED)
        arrived = None
        if source_pdf.upload_id and source_pdf.size_bytes == size_bytes:
            arrived = storage.list_uploaded_parts(name, source_pdf.upload_id)
            if arrived is None and storage.exists(name):
                return UploadPlan(PARTS, PART_BYTES)  # joined already, and only not checked yet
        if arrived is None:
            source_pdf.upload_id = storage.start_upload(name)
            arrived = {}
        source_pdf.file.name = name
        source_pdf.size_bytes = size_bytes
        source_pdf.page_count = None
        source_pdf.save()  # also says that somebody is still at it (``abandoned``)
    missing = [number for number, size in measure_parts(size_bytes).items() if arrived.get(number) != size]
    return UploadPlan(
        PARTS,
        PART_BYTES,
        part_urls={
            number: storage.sign_part(name, source_pdf.upload_id, number, seconds=LINK_SECONDS) for number in missing
        },
    )


def measure_parts(size_bytes: int) -> dict[int, int]:
    """The size of each part of a file, by its number from 1."""
    count = math.ceil(size_bytes / PART_BYTES)
    return {number: min(PART_BYTES, size_bytes - (number - 1) * PART_BYTES) for number in range(1, count + 1)}


def name_pdf(sha256: str) -> str:
    return f"pdfs/{sha256}.pdf"
