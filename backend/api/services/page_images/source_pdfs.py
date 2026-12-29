"""The row of a stored PDF.

Mushafs made from the same file share its bytes, its row and its page images. A mushaf
finds them by ``pdf_sha256``.
"""

from __future__ import annotations

from api.models import Mushaf, SourcePdf


def find_source_pdf_of_mushaf(mushaf: Mushaf) -> SourcePdf:
    """The mushaf's PDF. Mushafs from before this table get its row here, the first time
    it is asked for. Raises ``FileNotFoundError`` for a mushaf whose PDF is gone."""
    found = SourcePdf.objects.filter(sha256=mushaf.pdf_sha256).first()
    if found is not None:
        return found
    if not mushaf.pdf_file:
        raise FileNotFoundError(f"Mushaf {mushaf.pk} has no PDF")
    return record_source_pdf(
        sha256=mushaf.pdf_sha256,
        name=mushaf.pdf_file.name or "",
        size_bytes=mushaf.pdf_file.size,
        page_count=mushaf.pdf_page_count,
    )


def record_source_pdf(*, sha256: str, name: str, size_bytes: int, page_count: int) -> SourcePdf:
    """The row of a PDF that is in the storage and has been counted."""
    source_pdf, _ = SourcePdf.objects.update_or_create(
        sha256=sha256, defaults={"file": name, "size_bytes": size_bytes, "page_count": page_count}
    )
    return source_pdf


def is_pdf_used_by_other_mushafs(mushaf: Mushaf) -> bool:
    return Mushaf.objects.filter(pdf_sha256=mushaf.pdf_sha256).exclude(pk=mushaf.pk).exists()


def delete_row_of_unused_pdf(sha256: str) -> None:
    """Once the last mushaf of a PDF is gone. The rows of its page images go with it, and a
    drawing that is still at it finds no row, and stops."""
    if not Mushaf.objects.filter(pdf_sha256=sha256).exists():
        SourcePdf.objects.filter(sha256=sha256).delete()
