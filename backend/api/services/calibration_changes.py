"""What changed around a page's Ink since it was read — said, never enforced.

A draft is read from its page's lines as they were that day. When one of them changes
later (cut otherwise or erased on in Lines, saved again in Review, a template captured
again), or a neighbouring page now gives a word they share other ink, the page may be
worth another look. That is all it is: **the page stays open for editing, preview and
confirmation, and what a person approved stays approved.** The draft keeps the pictures
it was read from, and all its boxes are in page pixels, so its decisions still point at
the same ink.

    page_document       describe_page_changes     what the editor's notice says
    "Keep as it is"     accept_page_changes       and so does a confirmation: a person looked
    processing again    has_page_changed          allowed only when there is something new

Accepting is written on each changed row (``accepted_state``) as the state it was accepted
in, so the same change is never said twice and a later one is.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from api.models import CalibrationReview, CalibrationSnapshot, Line, LineTypeChoices, Mushaf
from api.services import calibration_snapshots as snapshots
from api.services.blob_contents import TEXT_ROLES
from api.services.calibration_examples import find_confirmed_revision_of_review
from api.services.calibration_places import find_lines_of_rows

Doc = dict[str, Any]
#: The ink given to some words: ``[word id, blob id, role]``, sorted.
WordInk = list[list[Any]]


@dataclass(frozen=True)
class ChangedRow:
    """A row of a draft whose sources are no longer what it was read from."""

    row: Doc
    #: The line in its place now; None when it is gone from the page.
    line: Line | None
    #: That line's sources, as a snapshot taken now would be signed.
    fingerprint: str | None
    #: One of the page's own lines, saved again under a new id: a confirmed page's words
    #: went with the old one, so it is told again even when nothing else about it is new.
    is_replaced: bool = False
    #: Its sources are not those of the snapshot the row was read from.
    is_measured_otherwise: bool = True
    #: A context row only: the ink its confirmed page gives the shared words, when that
    #: is not the ink this page was read with.
    neighbour_ink: WordInk | None = None

    @property
    def is_accepted(self) -> bool:
        return not self.is_replaced and self.row.get("accepted_state") == self.state

    @property
    def state(self) -> str:
        """What was found, by content and never by id, so a copy of the mushaf keeps what
        was accepted in the original."""
        return snapshots.digest_json([self.fingerprint, self.neighbour_ink])


def describe_page_changes(mushaf: Mushaf, document: Doc) -> Doc:
    """The changes nobody has accepted yet, for the editor's notice, and whether the page
    has any at all, accepted or not (``can_process_again``)."""
    lines = find_changed_lines(mushaf, document.get("lines", []))
    context = find_changed_context(mushaf, document)
    new_lines = [change for change in lines if not change.is_accepted]
    new_context = [change for change in context if not change.is_accepted]
    return {
        "stale": bool(new_lines),
        "context_stale": bool(new_context),
        "can_process_again": bool(lines or context),
        "changes": {
            "lines": sorted(change.row["line_number"] for change in new_lines),
            "every_line": bool(new_lines) and len(new_lines) == len(document["lines"]),
            "ayat_differ": bool(new_lines) and do_ayat_differ(mushaf, document["lines"]),
            "pages": sorted({change.row["page_number"] for change in new_context}),
            "signature": sign_changes(new_lines + new_context),
        },
    }


def sign_changes(changes: list[ChangedRow]) -> str:
    """Names exactly these changes: what a person accepts is what they were shown."""
    return snapshots.digest_json(sorted([change.row["snapshot_id"], change.state] for change in changes))


def has_page_changed(mushaf: Mushaf, document: Doc) -> bool:
    """Whether processing the page again would read anything new."""
    return bool(find_changed_lines(mushaf, document.get("lines", [])) or find_changed_context(mushaf, document))


def has_unaccepted_changes(mushaf: Mushaf, document: Doc) -> bool:
    changes = find_changed_lines(mushaf, document.get("lines", [])) + find_changed_context(mushaf, document)
    return any(not change.is_accepted for change in changes)


def accept_page_changes(mushaf: Mushaf, document: Doc) -> list[ChangedRow]:
    """A person looked at the page as it is now and keeps its Ink: point its rows at the
    lines there now, and mark every change as seen. In place. Returns the changes."""
    changes = find_changed_lines(mushaf, document.get("lines", [])) + find_changed_context(mushaf, document)
    for change in changes:
        if change.line is not None:
            change.row.update(line_id=str(change.line.pk), line_number=change.line.line_number)
        change.row["accepted_state"] = change.state
    return changes


# ---------------------------------------------------------------------------
# The page's own lines
# ---------------------------------------------------------------------------
def find_changed_lines(mushaf: Mushaf, rows: list[Doc]) -> list[ChangedRow]:
    """The rows whose snapshot no longer describes the line they were read from: its box,
    segments, strokes or templates changed, or the page's lines were saved again."""
    if not rows:
        return []
    lines = find_lines_of_rows(rows, list(query_text_lines(mushaf, {row["page_number"] for row in rows})))
    measured = {
        str(pk): fingerprint
        for pk, fingerprint in CalibrationSnapshot.objects.filter(
            mushaf=mushaf, pk__in=[row["snapshot_id"] for row in rows]
        ).values_list("pk", "fingerprint")
    }
    changed = []
    for row in rows:
        line = lines.get(row["snapshot_id"])
        fingerprint = snapshots.source_fingerprint(line) if line is not None else None
        is_replaced = line is not None and str(line.pk) != row["line_id"]
        is_measured_otherwise = fingerprint != measured.get(row["snapshot_id"])
        if is_replaced or is_measured_otherwise:
            changed.append(ChangedRow(row, line, fingerprint, is_replaced, is_measured_otherwise))
    return changed


def query_text_lines(mushaf: Mushaf, pages: set[int]) -> Any:
    return (
        Line.objects.filter(page__mushaf=mushaf, page__page_number__in=pages, type=LineTypeChoices.TEXT)
        .select_related("page__mushaf")
        .order_by("page__page_number", "line_number")
    )


def do_ayat_differ(mushaf: Mushaf, rows: list[Doc]) -> bool:
    """Whether the page's lines now hold other ayat than the draft was read with — a
    segment renumbered, a line added or taken away. Only then may its *words* be other
    words; any other change leaves the text as it was."""
    read = {
        str(pk): metadata
        for pk, metadata in CalibrationSnapshot.objects.filter(
            mushaf=mushaf, pk__in=[row["snapshot_id"] for row in rows]
        ).values_list("pk", "metadata")
    }
    then = [
        [data["sura"], [segment["aya_number"] for segment in data["segments"]]]
        for row in rows
        if (data := read.get(row["snapshot_id"])) is not None
    ]
    now = [
        [line.sura_id, list(line.segments.order_by("segment_order").values_list("aya_number", flat=True))]
        for line in query_text_lines(mushaf, {row["page_number"] for row in rows})
    ]
    return then != now


# ---------------------------------------------------------------------------
# The neighbouring pages' lines
# ---------------------------------------------------------------------------
def find_changed_context(mushaf: Mushaf, document: Doc) -> list[ChangedRow]:
    """The neighbouring lines that changed since the page was read, and those whose page
    now gives a word of this page's ayat other ink than this page was read with. A
    neighbour confirmed just as it was read here is no change."""
    rows = document.get("context", [])
    if not rows:
        return []
    # Only the ink matters here, not whether the neighbour's lines were saved again.
    changed = {
        change.row["snapshot_id"]: replace(change, is_replaced=False)
        for change in find_changed_lines(mushaf, rows)
        if change.is_measured_otherwise
    }
    confirmed = find_confirmed_rows(mushaf, {row["page_number"] for row in rows})
    words = {word["id"] for word in document.get("stream", [])}
    for row in rows:
        neighbour = confirmed.get(row["snapshot_id"])
        if neighbour is None or row["snapshot_id"] in changed:
            continue
        ink = list_ink_of_words(neighbour, words)
        if ink != list_ink_of_words(row, words):
            line = Line.objects.filter(pk=row["line_id"]).first()
            changed[row["snapshot_id"]] = ChangedRow(row, line, None, neighbour_ink=ink)
    return list(changed.values())


def list_ink_of_words(row: Doc, words: set[int]) -> WordInk:
    """The text blobs a row gives to these words, with each one's role."""
    return sorted(
        [allocation["word_id"], blob["id"], blob["role"]]
        for blob in row["blobs"]
        if blob["role"] in TEXT_ROLES and not blob.get("erased")
        for allocation in blob.get("allocations") or []
        if allocation["word_id"] in words
    )


def find_confirmed_rows(mushaf: Mushaf, pages: set[int]) -> dict[str, Doc]:
    """The rows of *confirmed* pages, by snapshot id — a neighbour's approved lines.

    Only confirmed ones: a neighbour's draft is somebody's work in progress, and
    treating it as settled would let one unfinished page constrain another.
    """
    found: dict[str, Doc] = {}
    for review in CalibrationReview.objects.filter(
        mushaf=mushaf, page_number__in=pages, confirmed_revision__isnull=False
    ).defer("payload"):
        revision = find_confirmed_revision_of_review(review)
        if revision is not None:
            found.update({row["snapshot_id"]: row for row in revision.payload.get("lines", [])})
    return found


__all__ = [
    "accept_page_changes",
    "describe_page_changes",
    "find_changed_lines",
    "find_confirmed_rows",
    "has_page_changed",
    "has_unaccepted_changes",
]
