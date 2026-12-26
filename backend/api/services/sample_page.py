"""The landing page's sample of the results: one finished page of a published mushaf,
picked at random on every visit.

    list_finished_pages   every page that passes the checks below, by mushaf; cached
    pick_finished_page    a random mushaf, then a random page of it, checked again
    build_sample_page     everything the landing section draws for that page

A page is finished when all of these hold:

    its mushaf is published              Mushaf.visibility
    its ayat were reviewed               Page.reviewed (processing again resets it)
    its lines were checked               Page.lines_finalized
    every line's image was exported      Line.line_png
    Ink approved it, unchanged since     CalibrationReview.confirmed_revision == revision
    and its lines have not changed since the calibration document's ``stale``
      (or a person kept it as it is)

The last needs every line's snapshot measured against the line, so it is asked only
of the page picked: one that fails it is left out and another is picked.

Reachable without a session. Nothing here writes. A mushaf need not be anyone's to be
shown: it is published, and only a finished page of it is served.
"""

import random
import uuid
from typing import Any

from django.core.cache import cache
from django.db.models import Exists, F, OuterRef, Q, QuerySet

from api.models import CalibrationReview, Line, Mushaf, Page, VisibilityChoices
from api.services import calibration, gallery_pages

#: Where the list of finished pages is kept, and for how long. A page finished in the
#: meantime waits that long to be picked; one that stops being finished is caught by
#: the second check.
FINISHED_PAGES_CACHE_KEY = "sample-page:finished"
FINISHED_PAGES_MAX_AGE = 5 * 60
#: How many picks a visit may try before it says there is nothing to show.
MAX_PICKS = 8
#: A sample is a random page, so no cache may keep it long; a minute spares a burst.
SAMPLE_CACHE_CONTROL = "public, max-age=60"
#: What the landing page does not need of a calibration document: the editor's
#: working state, the neighbouring pages' lines and the reading's inputs.
EDITOR_ONLY_KEYS = ("settings", "stream", "context", "issues", "noise", "shortages", "library")


def build_sample_page() -> dict[str, Any] | None:
    """A random finished page as the landing section draws it, or None when no page
    is finished.

    ``page``, ``line_images`` and ``ayat`` are what the gallery viewer reads for a page
    (``gallery_pages.build_published_page``); ``calibration`` is the page's approved
    Ink, in the shape the Ink editor reads, for its word player.
    """
    picked = pick_finished_page()
    if picked is None:
        return None
    mushaf, page_number, document = picked
    payload, _cache_control = gallery_pages.build_published_page(mushaf.id, page_number, user=None)
    return {
        "mushaf": {
            "id": str(mushaf.id),
            "name": mushaf.name,
            "qiraa": mushaf.rawi.name if mushaf.rawi else None,
        },
        "page_number": page_number,
        **payload,
        "calibration": trim_calibration_document(document),
    }


def pick_finished_page() -> tuple[Mushaf, int, dict[str, Any]] | None:
    """A random mushaf among those with a finished page, then a random finished page
    of it, with its calibration document. Each pick is checked again, staleness
    included; a pick that fails is left out and another is made."""
    remaining = {mushaf_id: list(pages) for mushaf_id, pages in list_finished_pages().items()}
    for _attempt in range(MAX_PICKS):
        remaining = {mushaf_id: pages for mushaf_id, pages in remaining.items() if pages}
        if not remaining:
            return None
        mushaf_id = random.choice(sorted(remaining))
        page_number = random.choice(remaining[mushaf_id])
        remaining[mushaf_id].remove(page_number)
        mushaf = find_published_mushaf(mushaf_id)
        if mushaf is None or not query_finished_pages().filter(mushaf=mushaf, page_number=page_number).exists():
            continue
        document = calibration.page_document(mushaf, page_number)
        if document["processed"] and not document["needs_processing"] and not document["stale"]:
            return mushaf, page_number, document
    return None


def list_finished_pages() -> dict[str, list[int]]:
    """Every finished page's number, by its mushaf's id — all but the staleness
    check, which is left to the pick. Kept for ``FINISHED_PAGES_MAX_AGE``."""
    finished: dict[str, list[int]] | None = cache.get(FINISHED_PAGES_CACHE_KEY)
    if finished is None:
        finished = {}
        for mushaf_id, page_number in query_finished_pages().values_list("mushaf_id", "page_number"):
            finished.setdefault(str(mushaf_id), []).append(page_number)
        cache.set(FINISHED_PAGES_CACHE_KEY, finished, FINISHED_PAGES_MAX_AGE)
    return finished


def query_finished_pages() -> QuerySet[Page]:
    """The pages that pass every check but staleness (see the module's docstring)."""
    lines = Line.objects.filter(page=OuterRef("pk"))
    unexported = lines.filter(Q(line_png__isnull=True) | Q(line_png=""))
    approved = CalibrationReview.objects.filter(
        mushaf=OuterRef("mushaf"),
        page_number=OuterRef("page_number"),
        confirmed_revision=F("revision"),
    )
    return Page.objects.filter(
        mushaf__visibility=VisibilityChoices.PUBLISHED,
        reviewed=True,
        lines_finalized=True,
    ).filter(Exists(lines), ~Exists(unexported), Exists(approved))


def find_published_mushaf(mushaf_id: str) -> Mushaf | None:
    """The mushaf, if it is (still) published."""
    try:
        identifier = uuid.UUID(mushaf_id)
    except ValueError:
        return None
    return Mushaf.objects.filter(pk=identifier, visibility=VisibilityChoices.PUBLISHED).select_related("rawi").first()


def trim_calibration_document(document: dict[str, Any]) -> dict[str, Any]:
    """A calibration document without what only the editor uses, and with the empty
    lists the browser's reader expects in their place."""
    trimmed = {key: value for key, value in document.items() if key not in EDITOR_ONLY_KEYS}
    trimmed.update(context=[], issues=[])
    return trimmed
