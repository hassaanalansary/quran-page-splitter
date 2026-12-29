"""Gets the PDF once, onto the container's own disk. Every page is drawn from that copy."""

from __future__ import annotations

import hashlib
import http.client
import shutil
from pathlib import Path

from page_drawer.http_requests import send_request
from page_drawer.unusable_pdf import UnusablePdfError


def download_pdf(pdf_url: str, pdf_sha256: str, pdf_path: Path) -> None:
    """Raises ``UnusablePdfError`` when the file is not the one that was announced. Its
    hash is the name of its images, and other mushafs will share them by that name."""

    def write_to_disk(response: http.client.HTTPResponse) -> None:
        with pdf_path.open("wb") as pdf_file:
            shutil.copyfileobj(response, pdf_file, length=1024 * 1024)
        if response.length:  # what is still missing: the connection was cut
            raise http.client.IncompleteRead(b"", response.length)

    send_request("GET", pdf_url, read_response=write_to_disk)
    with pdf_path.open("rb") as pdf_file:
        if hashlib.file_digest(pdf_file, "sha256").hexdigest() != pdf_sha256:
            raise UnusablePdfError(UnusablePdfError.WRONG_FILE)
