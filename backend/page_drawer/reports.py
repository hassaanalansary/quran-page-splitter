"""What the program tells ``REPORT_URL``, one small JSON at a time."""

from __future__ import annotations

import http
import json
import urllib.error
from typing import Any

from page_drawer.http_requests import send_request


class DrawingNoLongerWantedError(Exception):
    """The PDF was deleted while its pages were being drawn, or somebody else draws them."""


def report_start(report_url: str) -> None:
    """Before the download, which takes a while. A container that says nothing for half a
    minute after it was asked for is given up."""
    send_report(report_url, {"started": True})


def report_page_count(report_url: str, page_count: int) -> set[int]:
    """Returns the pages that are drawn already."""
    answer = send_report(report_url, {"page_count": page_count})
    return set(answer.get("drawn_pages", ()))


def report_drawn_page(report_url: str, pdf_page: int, size: tuple[int, int]) -> None:
    width, height = size
    send_report(report_url, {"drawn_page": pdf_page, "width": width, "height": height})


def report_end(report_url: str) -> None:
    """Every page was tried. One that could not be drawn is left out."""
    send_report(report_url, {"finished": True})


def report_unusable_pdf(report_url: str, code: str) -> None:
    send_report(report_url, {"error": code})


def send_report(report_url: str, report: dict[str, Any]) -> dict[str, Any]:
    """The answer, or an empty one. Raises ``DrawingNoLongerWantedError`` for a 410."""
    try:
        answer = send_request("POST", report_url, body=json.dumps(report).encode(), content_type="application/json")
    except urllib.error.HTTPError as error:
        if error.code == http.HTTPStatus.GONE:
            raise DrawingNoLongerWantedError from error
        raise
    return dict(json.loads(answer)) if answer else {}
