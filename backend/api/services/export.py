"""How one final transparent line PNG is made from a page's coordinates + erase strokes.

The steps, each a function here. ``exports.render_page`` runs them over a whole page,
and ``exports`` as a whole is what stores the results and bundles them:

Each line is cropped from the freshly rendered page, its white background is
made transparent, on a line with ``erase_edge_ink`` every piece of ink reaching over
its top or bottom edge is cut, and eraser strokes are punched out of the alpha channel —
and so, pixel for pixel, is every blob a person erased in Calibrate. The export's
``line_png_size`` then sets its height: the line's own box; or
centred on a transparent canvas the size of that page's largest line, so the whole
page exports at one size; or cut down to its first and last inked row, with the
rows cut off recorded so its place on the page can still be told; or
cut so first and then centred on a canvas the size of the page's tallest cut line.

All of that happens at the 300 DPI the page is worked on. Only then is the finished
line written out (``encode_line_png``), at the export's ``line_png_dpi``:

    a text or besmella line  ink as alpha — how much ink each pixel holds, one byte
                             a pixel, the page's own ink grey taken as solid; the
                             app colours it (core.imaging.ink_alpha)
    a sura header            in its own colours, as printed

Two small downloads are built here too: one page's stored PNGs as a zip
(``build_lines_zip_of_page``), and the aya coordinates (``coordinates_json``).
"""

import shutil
import uuid
import zipfile
from tempfile import SpooledTemporaryFile

import numpy as np
from django.db.models import Prefetch
from ninja.errors import HttpError
from PIL import Image, ImageDraw

from accounts.models import User
from api import i18n
from api.models import (
    Line,
    LineTypeChoices,
    Page,
    Segment,
)
from api.services import coordinates
from api.services import mushaf as mushaf_service
from core.imaging import apply_eraser_stroke, find_edge_ink, find_ink, make_transparent
from core.imaging.ink_alpha import (
    encode_colour_png,
    encode_ink_alpha_png,
    find_ink_coverage,
    scale_colour_image,
    scale_coverage,
    scale_size,
)

#: Keep small archives in RAM; larger ones spill to a temp file on disk.
ZIP_SPOOL_BYTES = 16 * 1024 * 1024


def build_lines_zip_of_page(
    *, user: User | None, mushaf_id: uuid.UUID, page_number: int
) -> tuple[str, SpooledTemporaryFile]:
    """One page's stored line PNGs as a zip, ready to stream as a download.

    Entries are laid out as ``page-0007/line-03.png``, as in the whole mushaf's
    ``lines.zip`` (``exports.write_copy``). Only lines that were actually exported are
    included — nothing is rendered here.
    """
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    lines = (
        Line.objects.filter(page__mushaf=mushaf, page__page_number=page_number)
        .exclude(line_png="")
        .exclude(line_png=None)
        .order_by("line_number")
    )

    # Deliberately not a context manager: the caller streams this file out as the
    # response body and closes it when the download finishes.
    buffer: SpooledTemporaryFile = SpooledTemporaryFile(max_size=ZIP_SPOOL_BYTES)  # noqa: SIM115
    written = 0
    # Already-compressed PNGs: storing them is much faster and no bigger.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for line in lines:
            name = line.line_png.name
            if not name or not line.line_png.storage.exists(name):
                continue  # media file went missing — skip rather than fail the download
            arcname = f"page-{page_number:04d}/line-{line.line_number:02d}.png"
            with line.line_png.open("rb") as source, archive.open(arcname, "w") as target:
                shutil.copyfileobj(source, target)
            written += 1

    if not written:
        buffer.close()
        raise HttpError(404, i18n.t("lines_no_export"))

    buffer.seek(0)
    return f"{make_download_filename_stem(mushaf.name)}-p{page_number:04d}-lines.zip", buffer


def coordinates_json(mushaf_id: uuid.UUID, *, user: User | None) -> tuple[str, dict]:
    """Assemble the downloadable aya-coordinates document (schema ``aya-bbox/v1``).

    One entry per aya per page, in reading order (line by line, right-to-left
    within a line). An aya's rects are its segments' boxes: x/w from the segment,
    y/h from the band of the segment's line (``coordinates.find_line_band``) — the
    line as detection found it and Review corrected it, never the cut Finalize trims
    and pads, which reaches into the neighbouring lines. Pages without aya data are
    omitted.
    """
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    pages = (
        Page.objects.filter(mushaf=mushaf)
        .order_by("page_number")
        .prefetch_related(
            Prefetch(
                "lines",
                queryset=Line.objects.order_by("line_number").prefetch_related(
                    Prefetch("segments", queryset=Segment.objects.order_by("segment_order"))
                ),
            )
        )
    )
    pages_out = []
    for page in pages:
        ayas: dict[tuple[int, int], dict] = {}
        for line in page.lines.all():
            if line.sura_id is None:
                continue
            band_y, band_h = coordinates.find_line_band(line)
            for segment in line.segments.all():
                if segment.aya_number is None:
                    continue
                entry = ayas.setdefault(
                    (line.sura_id, segment.aya_number),
                    {"sura": line.sura_id, "aya": segment.aya_number, "rects": []},
                )
                entry["rects"].append({"x": segment.bbox_x, "y": band_y, "w": segment.bbox_w, "h": band_h})
        if ayas:
            pages_out.append({"page": page.page_number, "ayas": list(ayas.values())})

    doc = {
        "schema": "aya-bbox/v1",
        "mushaf": {
            "id": str(mushaf.id),
            "name": mushaf.name,
            "qiraa": mushaf.rawi.name if mushaf.rawi else None,
            "pages": mushaf.last_quran_pdf_page - mushaf.first_quran_pdf_page + 1,
        },
        "pages": pages_out,
    }
    return f"{make_download_filename_stem(mushaf.name)}-coordinates.json", doc


def make_download_filename_stem(name: str) -> str:
    """A header-safe download filename stem (alnum/dash/underscore only)."""
    cleaned = "".join(c if c.isalnum() or c in "-_" else "-" for c in name.strip())
    return cleaned.strip("-") or "mushaf"


def pad_image_to_size(rgba: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Centre ``rgba`` on a fully transparent canvas of ``size``.

    Padding only ever *adds* space — the caller sizes the canvas from the
    largest line on the page, so nothing can be cropped. Centring keeps the
    glyphs optically in the middle of their band, which is what reproduces the
    original page when the lines are stacked back up.
    """
    width, height = size
    if rgba.width == width and rgba.height == height:
        return rgba
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    canvas.paste(rgba, ((width - rgba.width) // 2, (height - rgba.height) // 2))
    return canvas


def crop_to_ink_rows(rgba: Image.Image) -> tuple[Image.Image, int, int]:
    """Cut a line image down to its first and last row with anything opaque left,
    and say how many rows came off the top and the bottom. The width is kept, so
    every line still spans the page column.

    A line with no ink left at all is returned whole: a PNG has to have a row.
    """
    rows = np.flatnonzero(np.asarray(rgba.getchannel("A")).any(axis=1))
    if rows.size == 0:
        return rgba, 0, 0
    top, last = int(rows[0]), int(rows[-1])
    return rgba.crop((0, top, rgba.width, last + 1)), top, rgba.height - 1 - last


def encode_line_png(rgba: Image.Image, *, line_type: str, ink_black: int, dpi: int) -> bytes:
    """A finished 300 DPI line image as the PNG bytes stored for it, at ``dpi``.

    A sura header keeps its colours. Any other line is ink as alpha: how much ink
    each pixel holds, ``ink_black`` and darker taken as solid, in a one-byte-a-pixel
    PNG the app colours when it draws it.
    """
    size = scale_size(rgba.size, dpi)
    if line_type == LineTypeChoices.SURA_HEADER:
        return encode_colour_png(scale_colour_image(rgba, size))
    return encode_ink_alpha_png(scale_coverage(find_ink_coverage(rgba, ink_black), size))


def render_line_image(image: Image.Image, line: Line, column: dict | None) -> Image.Image:
    """Crop one line out of a rendered page, make it transparent, cut its edge ink when
    the line asks for that, and punch the erasers out.

    Public because ``services.line_images`` needs the same crop to feed the
    word-boundary engine — a line whose PNG was never exported, or one that must
    line up with page coordinates, is cut here rather than read from disk. So the
    edge ink is cut here too, not only in the export: the snapshots Ink measures and
    labels come through here, and must not hold ink the line gave up in Finalize.
    """
    left, top, right, bottom = line_crop_box(image, line, column)
    rgba = make_transparent(image.crop((left, top, right, bottom)))
    if line.erase_edge_ink:
        cut_edge_ink(rgba, image, line, column)

    strokes = list(line.erase_strokes.all())
    if strokes:
        alpha = rgba.getchannel("A")
        draw = ImageDraw.Draw(alpha)
        for stroke in strokes:
            apply_eraser_stroke(
                draw,
                {"brush_size": stroke.brush_size, "points": stroke.points},
                left,
                top,
            )
        rgba.putalpha(alpha)

    return rgba


def line_crop_box(image: Image.Image, line: Line, column: dict | None) -> tuple[int, int, int, int]:
    """The (left, top, right, bottom) of the page a line image is cut from.

    The line cut spans the page's text-column bounds (coordinates.page_column);
    the line's own x/w track content extent (from segments) and are left
    untouched. Only the vertical extent (Y/H) comes from the line.
    """
    col_x = column["x"] if column else line.bbox_x
    col_w = column["w"] if column else line.bbox_w
    left, top = find_line_image_origin(line, column)
    right = min(image.width, col_x + col_w)
    bottom = min(image.height, line.bbox_y + line.bbox_h)
    return left, top, right, bottom


def find_line_image_origin(line: Line, column: dict | None) -> tuple[int, int]:
    """The page x and y of a line image's top-left pixel, as ``render_line_image`` cuts it."""
    return max(0, column["x"] if column else line.bbox_x), max(0, line.bbox_y)


def cut_edge_ink(rgba: Image.Image, image: Image.Image, line: Line, column: dict | None) -> None:
    """Punch out of a line image the ink of neighbouring lines reaching over its top
    or bottom edge (``core.imaging.edge_ink``). In place.

    Found on the line's raw cut of the page, before any brush stroke, so it does not
    depend on how a stroke is rasterised — the Finalize canvas runs the same rule on
    the same pixels to preview it, and must find exactly what this does.
    """
    edge = find_edge_ink(find_ink(image.crop(line_crop_box(image, line, column))))
    if not edge.any():
        return
    alpha = np.array(rgba.getchannel("A"))
    alpha[edge] = 0
    rgba.putalpha(Image.fromarray(alpha))


def cut_erased(rgba: Image.Image, origin: tuple[int, int], erased: tuple[np.ndarray, int, int]) -> None:
    """Punch the ink a person erased in Calibrate out of a line image's alpha. In place.

    ``erased`` is ``calibration.erased_ink``'s: a mask and the page x and y of its
    top-left; ``origin`` is the image's own. Exact to the pixel, unlike a brush stroke —
    and kept out of ``render_line_image``, which also feeds the snapshots the erase was
    made on.
    """
    mask, x, y = erased
    alpha = np.array(rgba.getchannel("A"))
    dx, dy = x - origin[0], y - origin[1]
    sx, sy, tx, ty = max(0, -dx), max(0, -dy), max(0, dx), max(0, dy)
    width = min(mask.shape[1] - sx, alpha.shape[1] - tx)
    height = min(mask.shape[0] - sy, alpha.shape[0] - ty)
    if width <= 0 or height <= 0:
        return
    alpha[ty : ty + height, tx : tx + width][mask[sy : sy + height, sx : sx + width]] = 0
    rgba.putalpha(Image.fromarray(alpha))
