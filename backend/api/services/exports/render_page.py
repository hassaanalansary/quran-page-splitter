"""One page's line images: rendered from the PDF, cut, cleaned and written as PNG bytes.

    cut_page_lines      the page's lines at 300 DPI, cut, cleaned and framed; the slow part
    encode_page_lines   those lines as PNG bytes at one resolution

They are two steps so that a page can be cut once and written at two resolutions: an
export copy's own, and that of the loose line images (``settings.STORED_LINE_PNG_DPI``).

Nothing is stored here. The one-page export (``export_page``) and the export job
(``jobs/kinds/line_export``) both cut their lines with this, so a line looks the same
whichever made it. How each step works on one line is in ``services.export``.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from api.models import INK_CROPPED_PNG_SIZES, PAGE_SIZED_PNG_SIZES, Line, LineTypeChoices, Mushaf, Page
from api.services import calibration, coordinates
from api.services.export import (
    crop_to_ink_rows,
    cut_erased,
    encode_line_png,
    find_line_image_origin,
    pad_image_to_size,
    render_line_image,
)
from api.services.files.local_copies import get_local_path
from core import pdf
from core.imaging.ink_alpha import measure_ink_black


@dataclass(frozen=True)
class CutLine:
    """One line's finished image, still at the 300 DPI the page is worked on."""

    line: Line
    image: Image.Image
    #: Rows a *tight* size cut off the line's box, so the image's place on the page can
    #: still be told. 0 for any other size.
    trim_top: int
    trim_bottom: int


@dataclass(frozen=True)
class CutPage:
    #: In line order.
    lines: list[CutLine]
    #: The grey this page's text is printed in, which is written as solid ink.
    ink_black: int


@dataclass(frozen=True)
class RenderedLine:
    line: Line
    png: bytes
    trim_top: int
    trim_bottom: int


def cut_page_lines(mushaf: Mushaf, page: Page, line_png_size: str) -> CutPage:
    """Every line image of ``page``, as tall as ``line_png_size`` asks for."""
    pdf_index = pdf.logical_to_pdf_index(mushaf.first_quran_pdf_page, page.page_number, page.source_pdf_page)
    image = Image.open(io.BytesIO(pdf.render_page(str(get_local_path(mushaf.pdf_file.name)), pdf_index)))
    image.load()

    column = coordinates.page_column(page)
    lines = list(page.lines.order_by("line_number").prefetch_related("erase_strokes"))
    # Blobs a person erased in Calibrate — noise the cutting left — go too.
    erased = calibration.erased_ink(mushaf, page.page_number, lines, image)

    # Cut up front rather than written one at a time: a page-sized canvas can only be
    # sized once every line on the page has been cut, erased and (when tight) cropped.
    # Fifteen RGBA line crops is a manageable amount to hold.
    cut_lines: list[tuple[Line, Image.Image, int, int]] = []
    for line in lines:
        rgba = render_line_image(image, line, column)
        if str(line.pk) in erased:
            cut_erased(rgba, find_line_image_origin(line, column), erased[str(line.pk)])
        trim_top = trim_bottom = 0
        if line_png_size in INK_CROPPED_PNG_SIZES:
            rgba, trim_top, trim_bottom = crop_to_ink_rows(rgba)
        cut_lines.append((line, rgba, trim_top, trim_bottom))

    canvas: tuple[int, int] | None = None
    if line_png_size in PAGE_SIZED_PNG_SIZES and cut_lines:
        canvas = (
            max(rgba.width for _, rgba, _, _ in cut_lines),
            max(rgba.height for _, rgba, _, _ in cut_lines),
        )
    # Sura headers keep their colours, so they say nothing about the text's grey.
    ink_black = measure_ink_black(rgba for line, rgba, _, _ in cut_lines if line.type != LineTypeChoices.SURA_HEADER)
    return CutPage(
        lines=[
            CutLine(line, pad_image_to_size(rgba, canvas) if canvas else rgba, trim_top, trim_bottom)
            for line, rgba, trim_top, trim_bottom in cut_lines
        ],
        ink_black=ink_black,
    )


def encode_page_lines(cut_page: CutPage, line_png_dpi: int) -> list[RenderedLine]:
    """The page's line images as PNG bytes at ``line_png_dpi``, in line order."""
    return [
        RenderedLine(
            cut.line,
            encode_line_png(cut.image, line_type=cut.line.type, ink_black=cut_page.ink_black, dpi=line_png_dpi),
            cut.trim_top,
            cut.trim_bottom,
        )
        for cut in cut_page.lines
    ]
