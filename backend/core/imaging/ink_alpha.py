"""A line image the way an app draws it: how much ink each pixel holds, at the
resolution asked for, in the smallest PNG that keeps it.

    measure_ink_black     the grey the page's ink is printed in
    find_ink_coverage     each pixel's share of ink, 0 (paper) to 255 (solid)
    scale_coordinate      one position at another resolution — the one rounding rule
    scale_size            a width and height at another resolution
    scale_coverage        coverage at another resolution, averaged by area
    scale_colour_image    an RGBA image at another resolution, averaged by area
    encode_ink_alpha_png  coverage as a one-byte-a-pixel PNG: black ink, alpha = coverage
    encode_colour_png     an RGBA image as a lossless PNG, a palette when it fits
    scale_label_map       a map of ids at another resolution, never blended
    is_ink_alpha_png      whether a PNG is ink as alpha

**Ink as alpha.** A line of text holds no colour worth keeping: it is ink on paper.
So each pixel stores only how strong the ink is there, and the app supplies the
colour when it draws (black on a light page, white on a dark one). PNG has no
alpha-only type, so the image is a palette PNG whose 256 entries are all black and
whose transparency chunk gives entry *i* an alpha of *i*: the pixel's index is its
coverage. One byte a pixel, and any viewer shows black ink on transparency.

**The page's own black.** A scan's ink is seldom pure black (one mushaf here prints
in a flat grey 32). Measured from the page, that grey becomes full ink, so the app's
colour comes out at full strength rather than faded by however grey the print was.

**Resolution.** Everything is worked on at ``WORKING_DPI``; only a finished image is
scaled, by area, so a pixel keeps the share of ink it covers.
"""

import io
from collections.abc import Iterable

import numpy as np
from PIL import Image

#: The resolution every page is rendered and worked on at.
WORKING_DPI = 300
#: A pixel at least this light is paper: ``make_transparent``'s threshold.
PAPER_LUMINANCE = 200
#: Which share of a page's ink pixels is allowed to be darker than its "black".
INK_BLACK_PERCENTILE = 10
#: The lightest grey taken for a page's black: a page this faint is noise, not ink.
MAX_INK_BLACK = 128


def measure_ink_black(images: Iterable[Image.Image]) -> int:
    """The grey a page's ink is printed in, measured over its line images: the
    luminance that ``INK_BLACK_PERCENTILE`` % of the ink pixels are darker than.

    Only drawn pixels lighter than paper count (alpha above 0, luminance below
    ``PAPER_LUMINANCE``). 0 — pure black — when there is no ink at all.
    """
    counts = np.zeros(256, dtype=np.int64)
    for image in images:
        luminance = np.asarray(image.convert("RGB").convert("L"))
        drawn = np.asarray(image.getchannel("A")) > 0
        ink = luminance[drawn & (luminance < PAPER_LUMINANCE)]
        counts += np.bincount(ink.ravel(), minlength=256)
    total = int(counts.sum())
    if total == 0:
        return 0
    rank = total * INK_BLACK_PERCENTILE / 100
    black = int(np.searchsorted(np.cumsum(counts), rank, side="left"))
    return min(black, MAX_INK_BLACK)


def find_ink_coverage(rgba: Image.Image, black: int) -> np.ndarray:
    """Each pixel's share of ink, from 0 to 255: paper is 0, ``black`` or darker is 255, and
    the greys between share it out in proportion. A pixel the image made transparent
    (paper, an eraser, ink cut from an edge) holds none."""
    luminance = np.asarray(rgba.convert("RGB").convert("L"), dtype=np.float32)
    share = np.clip((PAPER_LUMINANCE - luminance) / (PAPER_LUMINANCE - black), 0.0, 1.0)
    coverage = np.rint(share * 255).astype(np.uint8)
    coverage[np.asarray(rgba.getchannel("A")) == 0] = 0
    return coverage


def scale_coordinate(value: int, dpi: int) -> int:
    """A position in working pixels, in pixels at ``dpi``. Rounds half up, the same
    for negative positions, so every rect, size and map agrees to the pixel."""
    return (value * dpi + WORKING_DPI // 2) // WORKING_DPI


def scale_size(size: tuple[int, int], dpi: int) -> tuple[int, int]:
    """A width and height in working pixels, at ``dpi``; never below one pixel."""
    return max(1, scale_coordinate(size[0], dpi)), max(1, scale_coordinate(size[1], dpi))


def scale_coverage(coverage: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Coverage resampled to ``size`` (width, height), each pixel the average of the
    area it covers."""
    if (coverage.shape[1], coverage.shape[0]) == size:
        return coverage
    return np.asarray(Image.fromarray(coverage, "L").resize(size, Image.Resampling.BOX))


def scale_colour_image(rgba: Image.Image, size: tuple[int, int]) -> Image.Image:
    """An RGBA image resampled to ``size`` by area. Averaged premultiplied, so the
    colour of a transparent pixel does not bleed into its neighbours' edges."""
    if rgba.size == size:
        return rgba
    return rgba.convert("RGBa").resize(size, Image.Resampling.BOX).convert("RGBA")


def encode_ink_alpha_png(coverage: np.ndarray) -> bytes:
    """Coverage as PNG bytes: one palette index a pixel, all 256 entries black, entry
    *i* with an alpha of *i*."""
    image = Image.fromarray(coverage, "P")
    image.putpalette(bytes(768))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True, transparency=bytes(range(256)))
    return buffer.getvalue()


def encode_colour_png(rgba: Image.Image) -> bytes:
    """An RGBA image as lossless PNG bytes. Transparent pixels lose the colour they
    hid, which nothing shows; then an image with at most 256 colours (alpha counted)
    is written as a palette, and any other as RGBA."""
    pixels = np.array(rgba.convert("RGBA"))
    pixels[pixels[..., 3] == 0] = 0
    packed = pixels.view(np.uint32)[..., 0]
    colours, indices = np.unique(packed, return_inverse=True)
    buffer = io.BytesIO()
    if colours.size <= 256:
        # Viewed back as bytes, each colour is its four channels again, R G B A.
        entries = np.ascontiguousarray(colours).view(np.uint8).reshape(-1, 4)
        image = Image.fromarray(indices.reshape(packed.shape).astype(np.uint8), "P")
        image.putpalette(entries[:, :3].tobytes())
        image.save(buffer, format="PNG", optimize=True, transparency=entries[:, 3].tobytes())
    else:
        Image.fromarray(pixels, "RGBA").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def scale_label_map(labels: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """A map of ids (which word, which blob each pixel is) at ``size`` (width, height),
    each pixel taking the id under its centre. Never averaged: an average of two ids
    is a third."""
    height, width = labels.shape
    if (width, height) == size:
        return labels
    rows = np.minimum(((np.arange(size[1]) + 0.5) * height / size[1]).astype(np.int64), height - 1)
    columns = np.minimum(((np.arange(size[0]) + 0.5) * width / size[0]).astype(np.int64), width - 1)
    return labels[np.ix_(rows, columns)]


def is_ink_alpha_png(image: Image.Image) -> bool:
    """Whether an opened PNG is ink as alpha, as ``encode_ink_alpha_png`` writes it:
    a palette of black entries whose alphas run 0 to 255."""
    if image.mode != "P" or image.info.get("transparency") != bytes(range(256)):
        return False
    return not any(image.getpalette() or [])
