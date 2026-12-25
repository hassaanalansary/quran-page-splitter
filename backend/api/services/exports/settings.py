"""The choice an export copy is made with: one stored copy per choice. And how the loose
line images are written, which the choice of resolution does not change."""

from __future__ import annotations

from dataclasses import dataclass

from api.models import LinePngDpiChoices, Mushaf

#: The resolution of the loose line images (``Line.line_png``, the mushaf's ``lines``
#: folder), whatever resolution an export copy is made at: the one the page is worked on.
STORED_LINE_PNG_DPI: int = LinePngDpiChoices.DPI_300.value


@dataclass(frozen=True)
class ExportSettings:
    """How the line images of one export are written. Passed to whatever makes or places
    them, never read from the mushaf on the way: a visitor's export has settings of its
    own, and must not follow the owner's."""

    #: One of ``LinePngSizeChoices``.
    line_png_size: str
    #: One of ``LinePngDpiChoices``.
    line_png_dpi: int


def read_export_settings_of_mushaf(mushaf: Mushaf) -> ExportSettings:
    """The settings the owner saved on the mushaf, in its Export tab."""
    return ExportSettings(line_png_size=mushaf.line_png_size, line_png_dpi=mushaf.line_png_dpi)


def read_settings_of_stored_line_pngs(mushaf: Mushaf) -> ExportSettings:
    """How the loose line images are written, and so how to place things in them: the size
    the owner saved, always at ``STORED_LINE_PNG_DPI``."""
    return ExportSettings(line_png_size=mushaf.line_png_size, line_png_dpi=STORED_LINE_PNG_DPI)
