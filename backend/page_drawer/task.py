"""What to draw, and where to put it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class DrawingTask:
    """One PDF to draw. Every address is complete: the program adds only a page's name."""

    pdf_url: str
    pdf_sha256: str
    page_images_url: str
    report_url: str


def read_task_from_environment(environment: Mapping[str, str]) -> DrawingTask:
    """Raises ``KeyError`` with the name of the variable that is missing."""
    return DrawingTask(
        pdf_url=environment["PDF_URL"],
        pdf_sha256=environment["PDF_SHA256"],
        page_images_url=environment["PAGE_IMAGES_URL"].rstrip("/"),
        report_url=environment["REPORT_URL"],
    )
