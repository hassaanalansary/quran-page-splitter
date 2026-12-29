"""Uploading a PDF straight to the storage (``api.services.pdf_uploads``)."""

from typing import Annotated

from django.http import HttpRequest
from ninja import Path, Router, Schema
from pydantic import Field

from api.auth import current_user
from api.services.mushaf import create_mushaf_of_stored_pdf
from api.services.pdf_uploads.finish_upload import finish_pdf_upload
from api.services.pdf_uploads.start_upload import UploadPlan, plan_pdf_upload
from api.views.mushafs import MushafCreateOut, MushafForm

router = Router(tags=["PDF uploads"])

#: As a lower-case hex string. It is also the file's name in the storage.
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PdfUploadIn(Schema):
    sha256: Sha256
    size_bytes: int = Field(gt=0)
    #: The name of the mushaf to be made, to refuse one that is taken before the upload.
    mushaf_name: str


class PdfUploadOut(Schema):
    #: "stored": nothing to send. "parts": ``PUT`` each part to its link. "form": send the
    #: file to ``POST /api/mushafs``.
    way: str
    part_bytes: int
    #: Part number, from 1, to its link. Parts that have arrived are left out.
    part_urls: dict[int, str]


class MushafOfPdfIn(MushafForm):
    pdf_original_name: str = ""


@router.post("", response=PdfUploadOut)
def start_upload(request: HttpRequest, data: PdfUploadIn) -> UploadPlan:
    """Also asked again to go on with an upload: after a failure, or for new links."""
    return plan_pdf_upload(
        user=current_user(request),
        mushaf_name=data.mushaf_name,
        sha256=data.sha256,
        size_bytes=data.size_bytes,
    )


@router.post("/{sha256}/mushaf", response={201: MushafCreateOut})
def create_mushaf_of_upload(request: HttpRequest, sha256: Path[Sha256], data: MushafOfPdfIn) -> tuple[int, dict]:
    """The upload is complete, or was not needed: make the mushaf."""
    result = create_mushaf_of_stored_pdf(
        finish_pdf_upload(sha256),
        owner=current_user(request),
        name=data.name,
        qiraa=data.qiraa,
        first_quran_pdf_page=data.first_quran_pdf_page,
        last_quran_pdf_page=data.last_quran_pdf_page,
        pdf_original_name=data.pdf_original_name,
    )
    return 201, result
