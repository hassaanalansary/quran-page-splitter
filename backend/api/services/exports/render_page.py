"""One page's line images: rendered from the PDF, cut, cleaned and written as PNG bytes.

Nothing is stored here. The one-page export (``export_page``) and the export job
(``jobs/kinds/line_export``) both cut their lines with this, so a line looks the same
whichever made it. How each step works on one line is in ``services.export``.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from api.models import INK_CROPPED_PNG_SIZES, PAGE_SIZED_PNG_SIZES, Line, LineTypeChoices, Mushaf, Page
from api.services import calibration, coordinates, pdf
from api.services.export import (
    crop_to_ink_rows,
    cut_erased,
    encode_line_png,
    find_line_image_origin,
    pad_image_to_size,
    render_line_image,
)
from api.services.exports.settings import ExportSettings
from core.imaging.ink_alpha import measure_ink_black


@dataclass(frozen=True)
class RenderedLine:
    line: Line
    png: bytes
    #: Rows a *tight* size cut off the line's box, so the image's place on the page can
    #: still be told. 0 for any other size.
    trim_top: int
    trim_bottom: int


def render_page_lines(mushaf: Mushaf, page: Page, settings: ExportSettings) -> list[RenderedLine]:
    """Every line image of ``page`` as ``settings`` asks for it, in line order."""
    pdf_index = pdf.logical_to_pdf_index(mushaf.first_quran_pdf_page, page.page_number, page.source_pdf_page)
    image = Image.open(io.BytesIO(pdf.render_page(mushaf.pdf_file.path, pdf_index)))
    image.load()

    column = coordinates.page_column(page)
    lines = list(page.lines.order_by("line_number").prefetch_related("erase_strokes"))
    # Blobs a person erased in Calibrate — noise the cutting left — go too.
    erased = calibration.erased_ink(mushaf, page.page_number, lines)

    # Cut up front rather than written one at a time: a page-sized canvas can only be
    # sized once every line on the page has been cut, erased and (when tight) cropped.
    # Fifteen RGBA line crops is a manageable amount to hold.
    cut_lines: list[tuple[Line, Image.Image, int, int]] = []
    for line in lines:
        rgba = render_line_image(image, line, column)
        if str(line.pk) in erased:
            cut_erased(rgba, find_line_image_origin(line, column), erased[str(line.pk)])
        trim_top = trim_bottom = 0
        if settings.line_png_size in INK_CROPPED_PNG_SIZES:
            rgba, trim_top, trim_bottom = crop_to_ink_rows(rgba)
        cut_lines.append((line, rgba, trim_top, trim_bottom))

    canvas: tuple[int, int] | None = None
    if settings.line_png_size in PAGE_SIZED_PNG_SIZES and cut_lines:
        canvas = (
            max(rgba.width for _, rgba, _, _ in cut_lines),
            max(rgba.height for _, rgba, _, _ in cut_lines),
        )
    # The grey this page's text is printed in becomes solid ink. Sura headers keep
    # their colours, so they say nothing about it.
    ink_black = measure_ink_black(rgba for line, rgba, _, _ in cut_lines if line.type != LineTypeChoices.SURA_HEADER)

    rendered = []
    for line, rgba, trim_top, trim_bottom in cut_lines:
        framed = pad_image_to_size(rgba, canvas) if canvas else rgba
        png = encode_line_png(framed, line_type=line.type, ink_black=ink_black, dpi=settings.line_png_dpi)
        rendered.append(RenderedLine(line, png, trim_top, trim_bottom))
    return rendered
