"""The row of a stored PDF.

Mushafs made from the same file share its bytes, its row and its page images. A mushaf
finds them by ``pdf_sha256``.
"""

from __future__ import annotations

from api.models import Mushaf, SourcePdf
from api.services.files.stored_files import get_file_storage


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


def find_stored_pdf(sha256: str) -> SourcePdf | None:
    """The PDF with these bytes, if it is in the storage and has been counted. The storage
    is asked, not trusted: a row can outlive its file."""
    found = SourcePdf.objects.filter(sha256=sha256, page_count__isnull=False).first()
    if found is not None and get_file_storage().exists(found.file.name or ""):
        return found
    mushaf = find_mushaf_with_same_pdf(sha256)
    if mushaf is None:
        return None
    return record_source_pdf(
        sha256=sha256,
        name=mushaf.pdf_file.name or "",
        size_bytes=mushaf.pdf_file.size,
        page_count=mushaf.pdf_page_count,
    )


def find_mushaf_with_same_pdf(sha: str) -> Mushaf | None:
    """An existing mushaf whose stored files this upload can point at instead of
    writing its own copy, or ``None`` if there is no usable one.

    Uploads are named by content hash, so a row with the same ``pdf_sha256``
    already has these exact bytes on disk. Storage is checked rather than
    trusted: a row can outlive its file (a hand-cleaned media dir, a half-done
    storage migration), and pointing a new mushaf at a missing file would break
    it on the first render.
    """
    twins = Mushaf.objects.filter(pdf_sha256=sha).exclude(pdf_file="").order_by("created_at")
    for twin in twins.iterator():
        name = twin.pdf_file.name
        if name and twin.pdf_file.storage.exists(name):
            return twin
    return None


def record_source_pdf(*, sha256: str, name: str, size_bytes: int, page_count: int) -> SourcePdf:
    """The row of a PDF that is in the storage and has been counted."""
    source_pdf, _ = SourcePdf.objects.update_or_create(
        sha256=sha256,
        defaults={"file": name, "size_bytes": size_bytes, "page_count": page_count, "upload_id": ""},
    )
    return source_pdf


def is_pdf_used_by_other_mushafs(mushaf: Mushaf) -> bool:
    return Mushaf.objects.filter(pdf_sha256=mushaf.pdf_sha256).exclude(pk=mushaf.pk).exists()


def delete_row_of_unused_pdf(sha256: str) -> None:
    """Once the last mushaf of a PDF is gone. The rows of its page images go with it, and a
    drawing that is still at it finds no row, and stops."""
    if not Mushaf.objects.filter(pdf_sha256=sha256).exists():
        SourcePdf.objects.filter(sha256=sha256).delete()
