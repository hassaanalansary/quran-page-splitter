"""The version of a mushaf's work, as an export copy sees it.

One hash over everything an export reads: which pages there are, their line boxes, ayat,
erasers and word boxes, and how far each page's Ink got. A copy stores the hash it was
made from. When the mushaf's own is different now, the copy is older than the latest
edits, and its download says so.

It is made of values, never of a row's ``updated_at``. Exporting a line image touches its
line's row, and saving a page unchanged writes its rows anew. Neither changes what a copy
would hold.

Reading a whole mushaf's rows takes about a third of a second, so the pages that show the
copies ask ``read_recent_source_version``, which reads them again at most every
``SECONDS_A_VERSION_IS_RECENT``: a page polls while an export runs.
"""

from __future__ import annotations

import hashlib

from django.core.cache import cache
from django.db.models import Count, Max

from api.models import CalibrationReview, EraseStroke, Line, LineWord, Mushaf, Page, Segment

SECONDS_A_VERSION_IS_RECENT = 20


def read_recent_source_version(mushaf: Mushaf) -> str:
    """The version as it was at most ``SECONDS_A_VERSION_IS_RECENT`` ago."""
    version = cache.get(name_version_in_cache(mushaf))
    return version if version is not None else compute_source_version(mushaf)


def compute_source_version(mushaf: Mushaf) -> str:
    """The version as it is now. It is also what ``read_recent_source_version`` answers
    next, so a new copy is never compared with a version from before its export."""
    line_place = ("line__page__page_number", "line__line_number")
    digest = hashlib.sha256()
    for rows in (
        [(mushaf.first_quran_pdf_page, mushaf.last_quran_pdf_page)],
        Page.objects.filter(mushaf=mushaf)
        .order_by("page_number")
        .values_list("page_number", "source_pdf_page", "bbox_x", "bbox_y", "bbox_w", "bbox_h", "reviewed"),
        Line.objects.filter(page__mushaf=mushaf)
        .order_by("page__page_number", "line_number")
        .values_list(
            "page__page_number",
            "line_number",
            "type",
            "sura_id",
            "bbox_x",
            "bbox_y",
            "bbox_w",
            "bbox_h",
            "band_y",
            "band_h",
            "erase_edge_ink",
        ),
        Segment.objects.filter(line__page__mushaf=mushaf)
        .order_by(*line_place, "segment_order")
        .values_list(*line_place, "bbox_x", "bbox_w", "has_separator", "aya_number"),
        EraseStroke.objects.filter(line__page__mushaf=mushaf)
        .order_by(*line_place, "created_at", "id")
        .values_list(*line_place, "brush_size", "points"),
        # A review's revision moves with every change to its page's Ink.
        CalibrationReview.objects.filter(mushaf=mushaf)
        .order_by("page_number")
        .values_list("page_number", "revision", "confirmed_revision"),
        # Word boxes number in the tens of thousands. A line's are always deleted and
        # written together, so how many there are and when the last was written is enough.
        LineWord.objects.filter(line__page__mushaf=mushaf)
        .order_by()
        .values_list("line__page__mushaf")
        .annotate(Count("id"), Max("created_at")),
    ):
        digest.update(repr(list(rows)).encode())
    version = digest.hexdigest()
    cache.set(name_version_in_cache(mushaf), version, SECONDS_A_VERSION_IS_RECENT)
    return version


def name_version_in_cache(mushaf: Mushaf) -> str:
    return f"export-source-version:{mushaf.pk}"
