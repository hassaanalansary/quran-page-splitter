"""PDF helpers: hashing, page count, single-page rendering.

Pure functions — no ORM, no Django models. Page images are always rendered
on demand from the stored PDF (nothing is cached in the database).
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager

import fitz  # PyMuPDF

DEFAULT_DPI = 300


def sha256_of(data: bytes) -> str:
    """SHA-256 hex digest of the given bytes."""
    return hashlib.sha256(data).hexdigest()


def page_count(data: bytes) -> int:
    """Number of physical pages in a PDF given its raw bytes."""
    with fitz.open(stream=data, filetype="pdf") as doc:
        return int(doc.page_count)


@contextmanager
def open_document(pdf_path: str) -> Iterator[fitz.Document]:
    """Open a PDF once for a whole batch of renders.

    Opening per page costs a full parse of the document each time, which adds up
    over a several-hundred-page run — callers that render many pages should hold
    one handle and feed it to ``render_page_from``.
    """
    doc = fitz.open(pdf_path)
    try:
        yield doc
    finally:
        doc.close()


def render_page_from(doc: fitz.Document, pdf_index: int, dpi: int = DEFAULT_DPI) -> bytes:
    """Render one page (1-based physical index) of an already-open document."""
    zoom = dpi / 72.0  # PDF default resolution is 72 dpi
    matrix = fitz.Matrix(zoom, zoom)
    pixmap = doc.load_page(pdf_index - 1).get_pixmap(matrix=matrix)
    return bytes(pixmap.tobytes("png"))


def cut_out_page(pdf_path: str, pdf_index: int) -> bytes:
    """One page (1-based physical index) as a PDF of its own. The page's content is copied
    as it is, so this takes a few milliseconds where drawing the page takes hundreds."""
    with open_document(pdf_path) as doc, fitz.open() as single:
        single.insert_pdf(doc, from_page=pdf_index - 1, to_page=pdf_index - 1)
        return bytes(single.tobytes(garbage=1))


def page_sizes(pdf_path: str, dpi: int = DEFAULT_DPI) -> dict[int, tuple[int, int]]:
    """Every page's size in pixels as ``render_page`` would render it, by 1-based
    physical index — the page rectangle scaled and rounded outward, exactly what a
    render's pixmap measures, without rendering anything."""
    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    sizes: dict[int, tuple[int, int]] = {}
    with open_document(pdf_path) as doc:
        for index in range(doc.page_count):
            box = (doc.load_page(index).rect * matrix).irect
            sizes[index + 1] = (int(box.width), int(box.height))
    return sizes


def render_page(pdf_path: str, pdf_index: int, dpi: int = DEFAULT_DPI) -> bytes:
    """Render one PDF page (1-based physical index) to PNG bytes."""
    with open_document(pdf_path) as doc:
        return render_page_from(doc, pdf_index, dpi)


def logical_to_pdf_index(first_quran_pdf_page: int, page_number: int, source_pdf_page: int | None = None) -> int:
    """Map a logical Quran page to its physical PDF index.

    ``source_pdf_page`` overrides the offset rule when set (the per-page escape hatch).
    """
    if source_pdf_page is not None:
        return source_pdf_page
    return first_quran_pdf_page + page_number - 1
