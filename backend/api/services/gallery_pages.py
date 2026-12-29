"""A published mushaf, page by page: what the public viewer reads.

Reachable without a session, like ``services.gallery``, and kept beside it so the
public surface stays in a few files. Every function starts from
``mushaf_service.get_mushaf(..., write=False)``: a published mushaf is open to
anyone, an unpublished one to its owner only, and anyone else gets the same 404 a
mushaf that does not exist gives. Nothing here writes.

A page's drawing comes from the ``mushaf-export/v2`` builder
(``data_export.build_page_document``), so the viewer shows exactly what the export
download holds, with two small additions it needs to read well: the line images'
URLs, and each aya's full text and where it ends.
"""

import uuid
from typing import Any

from django.db.models import Q

from accounts.models import User
from api.models import Line, Mushaf, Segment, VisibilityChoices
from api.services import data_export, editing, word_inputs
from api.services import mushaf as mushaf_service
from api.services.media_urls import build_versioned_media_url
from quran.models import Aya, Word

#: A page image only changes when its PDF page is re-pointed, which a published
#: mushaf almost never sees.
IMAGE_MAX_AGE = 24 * 60 * 60
#: Page data changes when its owner keeps working, so a visitor sees that within minutes.
DATA_MAX_AGE = 5 * 60


def describe_cache_policy(mushaf: Mushaf, *, max_age: int) -> str:
    """The ``Cache-Control`` for a response about ``mushaf``.

    Published: anyone may keep it, browsers and proxies alike. Unpublished, which
    only its owner can be reading: nobody keeps it, so it can never be served to
    someone else, or after it is published, from a cache.
    """
    if mushaf.visibility == VisibilityChoices.PUBLISHED:
        return f"public, max-age={max_age}"
    return "private, no-cache"


def list_published_pages(mushaf_id: uuid.UUID, *, user: User | None) -> tuple[list[dict], str]:
    """Every processed page's summary, for the page picker and "go to sura", and
    the response's cache policy."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    pages = editing.list_pages(mushaf.id, user=user)
    return pages, describe_cache_policy(mushaf, max_age=DATA_MAX_AGE)


def find_published_pdf_page(mushaf_id: uuid.UUID, page_number: int, *, user: User | None) -> tuple[Mushaf, int, str]:
    """The mushaf, the PDF page that its page is on, and the cache policy of that page's
    image. Any page in the mushaf's range has one, processed or not: the scan is there
    either way."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    pdf_page = mushaf_service.find_pdf_page(mushaf, page_number)
    return mushaf, pdf_page, describe_cache_policy(mushaf, max_age=IMAGE_MAX_AGE)


def build_published_page(mushaf_id: uuid.UUID, page_number: int, *, user: User | None) -> tuple[dict, str]:
    """Everything the viewer draws for one processed page, and the response's cache policy.

    ``page`` is the page's ``mushaf-export/v2`` document (see docs/EXPORT_FORMAT.md);
    ``line_images`` maps a line number to its exported PNG's URL; ``ayat`` gives each
    aya on the page its full text, its word count and the page it ends on.
    404 outside the mushaf's range, and for a page not processed yet.
    """
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user, write=False)
    page = mushaf_service.get_page(mushaf, page_number)
    document = data_export.build_page_document(mushaf, page)
    payload = {
        "page": document,
        "line_images": find_line_image_urls(page.id),
        "ayat": describe_ayat_on_page(mushaf, document),
    }
    return payload, describe_cache_policy(mushaf, max_age=DATA_MAX_AGE)


def find_line_image_urls(page_id: uuid.UUID) -> dict[str, str]:
    """Each exported line's PNG URL, keyed by its line number. Media files are served
    to anyone (thumbnails are), so the viewer loads them straight from storage."""
    rows = (
        Line.objects.filter(page_id=page_id)
        .exclude(line_png__isnull=True)
        .exclude(line_png="")
        .values_list("line_number", "line_png", "updated_at")
    )
    urls = {}
    for line_number, name, updated_at in rows:
        url = build_versioned_media_url(name, updated_at)
        if url is not None:
            urls[str(line_number)] = url
    return urls


def list_ayat_of_document(document: dict[str, Any]) -> list[tuple[int, int]]:
    """``(sura, aya)`` of every aya a page document places, in reading order, once each."""
    seen: list[tuple[int, int]] = []
    for line in document["lines"]:
        for aya in line["ayat"]:
            key = (aya["sura"], aya["aya"])
            if aya["sura"] is not None and key not in seen:
                seen.append(key)
    return seen


def describe_ayat_on_page(mushaf: Mushaf, document: dict[str, Any]) -> list[dict]:
    """Each aya on the page: its full text and word count from the Quran text in the
    mushaf's counting system, and the page its ornament is on in this mushaf.

    The text and count are left out (``None``) for a mushaf with no riwaya, whose
    counting system is unknown; ``ends_on_page`` is ``None`` while no page closes it.
    """
    ayat = list_ayat_of_document(document)
    if not ayat:
        return []
    words_by_aya = find_words_of_ayat(mushaf, ayat)
    endings = find_pages_ending_ayat(mushaf, ayat, current_page=document["page"])
    described = []
    for sura, aya in ayat:
        words = words_by_aya.get((sura, aya))
        described.append(
            {
                "sura": sura,
                "aya": aya,
                "text": " ".join(words) if words is not None else None,
                "word_count": len(words) if words is not None else None,
                "ends_on_page": endings.get((sura, aya)),
            }
        )
    return described


def find_words_of_ayat(mushaf: Mushaf, ayat: list[tuple[int, int]]) -> dict[tuple[int, int], list[str]]:
    """The words of each of ``ayat``, in order. An aya runs from its first word to the
    word before the next aya's first word in the same counting system (the model has
    no end: the ayat tile the text). Empty for a mushaf whose counting system is unknown."""
    try:
        system = word_inputs.counting_system_for(mushaf)
    except LookupError:
        return {}
    match = Q()
    for sura, aya in ayat:
        match |= Q(sura_id=sura, number=aya)
    starts = {
        (sura, number): start
        for sura, number, start in Aya.objects.filter(match, counting_system=system).values_list(
            "sura_id", "number", "start_word_id"
        )
    }
    if not starts:
        return {}
    first, last = min(starts.values()), max(starts.values())
    following = sorted(
        Aya.objects.filter(counting_system=system, start_word_id__gt=first, start_word_id__lte=last).values_list(
            "start_word_id", flat=True
        )
    )
    after_last = (
        Aya.objects.filter(counting_system=system, start_word_id__gt=last)
        .order_by("start_word_id")
        .values_list("start_word_id", flat=True)
        .first()
    )
    if after_last is not None:
        following.append(after_last)
    ends = {}
    for key, start in starts.items():
        next_start = next((value for value in following if value > start), None)
        ends[key] = next_start - 1 if next_start is not None else None
    final = max((end for end in ends.values() if end is not None), default=None)
    words = Word.objects.filter(id__gte=first)
    if final is not None and all(end is not None for end in ends.values()):
        words = words.filter(id__lte=final)
    texts = dict(words.order_by("id").values_list("id", "text"))
    last_word = max(texts, default=first)
    return {
        key: [texts[word] for word in range(start, (ends[key] or last_word) + 1) if word in texts]
        for key, start in starts.items()
    }


def find_pages_ending_ayat(
    mushaf: Mushaf, ayat: list[tuple[int, int]], *, current_page: int
) -> dict[tuple[int, int], int]:
    """The page each of ``ayat`` ends on in this mushaf: where a segment closes it
    (``has_separator``). Should two pages both claim to close one, the nearest one
    from ``current_page`` onwards wins, else the nearest before it."""
    match = Q()
    for sura, aya in ayat:
        match |= Q(line__sura_id=sura, aya_number=aya)
    rows = Segment.objects.filter(match, line__page__mushaf=mushaf, has_separator=True).values_list(
        "line__sura_id", "aya_number", "line__page__page_number"
    )
    pages: dict[tuple[int, int], list[int]] = {}
    for segment_sura, segment_aya, page_number in rows:
        if segment_sura is not None and segment_aya is not None:
            pages.setdefault((segment_sura, segment_aya), []).append(page_number)
    return {
        key: min(numbers, key=lambda number: (number < current_page, abs(number - current_page)))
        for key, numbers in pages.items()
    }
