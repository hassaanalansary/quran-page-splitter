"""The image of one page: its name, and its way to the storage."""

from __future__ import annotations

import struct

from page_drawer.http_requests import send_request


def name_page_image(pdf_page: int) -> str:
    """``0005.png`` for the PDF's fifth page."""
    return f"{pdf_page:04d}.png"


def read_png_size(png: bytes) -> tuple[int, int]:
    """Width and height. They are the first two numbers of the first block of every PNG."""
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def upload_page_image(page_images_url: str, pdf_page: int, png: bytes) -> None:
    send_request("PUT", f"{page_images_url}/{name_page_image(pdf_page)}", body=png, content_type="image/png")
