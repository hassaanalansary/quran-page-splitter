"""The choice an export copy is made with. One stored copy per choice."""

from __future__ import annotations

from dataclasses import dataclass

from api.models import Mushaf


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
