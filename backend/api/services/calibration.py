"""Calibration review, one page at a time: process, correct, confirm, learn.

The loop the reviewer works in::

    process page N ─► review its blobs and words ─► preview ─► confirm
          ▲                                                       │
          └──────── examples from every confirmed page < N ◄──────┘

**What is decided where.** Every blob of a line is a *body* (part of a letter) or a
*mark* (anything else). The engine decides that for itself — ``ink.body_score``
prices each reading and the alignment picks the cheapest — unless someone has
already decided it:

* **the reviewer** — a role they set, or a blob they gave to a word, is a hard
  constraint the alignment cannot break (``core.word_boundary.inputs.BlobConstraint``);
* **calibration** — the fingerprint library built from the confirmed pages answers
  body or mark for every blob, with how sure it is. Not a lock but a *price*: reading
  a blob against a sure answer costs more than leaving a word a PAW short (see
  :func:`constrain_blob_to_decisions`). The engine's reading without it is kept beside, as the
  prediction record — see :func:`evaluation`.

Everything else keeps the frozen engine's scoring.

**What is stored.** The page's working *draft* lives on ``CalibrationReview.payload``
and changes with every save. Only three moments are written as immutable
``CalibrationRevision`` rows: what the engine proposed when the page was processed
(the prediction record the evaluation compares against) and each confirmation (the
only source of examples); a third kind, ``legacy``, archived hand-corrected boundaries
when those still existed. Nearest examples are not stored at all — Ink asks the
library about one blob when it is selected (:mod:`api.services.calibration_library`).
Confirming a page also writes its words
(``LineWord``), which is the only way words are written.

**The document.** One JSON shape travels between here and the editor::

    page, start, end          the page and the aya span read to cover it
    stream                    that span's words, in order
    lines                     this page's text lines — editable
    context                   neighbouring pages' lines of the same ayat — read-only
    issues                    what the last alignment found worth saying

and every line carries ``blobs`` (geometry, evidence, role, who decided it,
allocations to words, attention flags) and ``words`` (edges, always the extent of
the ink given to the word). All x and y are **page** pixels.
"""

from __future__ import annotations

import copy
import logging
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict
from typing import Any, cast

import numpy as np
from django.db import transaction

from accounts.models import User
from api.models import (
    ActivityTypeChoices,
    CalibrationReview,
    CalibrationRevision,
    CalibrationRevisionKind,
    CalibrationSnapshot,
    Line,
    LineTypeChoices,
    Mushaf,
    Page,
    Segment,
)
from api.services import activity, line_images, word_inputs
from api.services import calibration_snapshots as snapshots
from api.services.blob_contents import (
    DOCUMENT_FORMAT,
    FLAGS,
    SOME_BODY,
    SOME_MARK,
    TEXT_ROLES,
    find_contents_of_blob,
    find_decided_paws,
    is_document_current,
    is_mark_named_by_person,
    is_role_decided,
    read_decided_edit,
    read_decided_key,
    write_decided,
    write_reading,
)
from api.services.calibration_cuts import (
    CutRefused,
    LineRaster,
    cut_fits_blob,
    drop_cuts_that_no_longer_fit,
    piece_of_word,
    set_cut_from_edit,
)
from api.services.calibration_errors import refuse_request
from api.services.calibration_examples import (
    find_confirmed_revision_of_review,
    find_confirmed_revisions,
)
from api.services.calibration_settings import serialize_calibration_settings
from api.services.calibration_structure import (
    find_roles_allowed_for_blob,
    find_structure_taken_as_text,
    put_structure_back_into_text,
)
from api.services.fingerprint_store import (
    describe_library_for_draft,
    find_current_set,
    load_current_set,
    load_library_for_keys,
    read_library_record,
)
from api.services.habit_counts import load_mushaf_habits
from api.services.line_prices import list_span_keys, price_blobs_by_library_keys
from api.services.page_reader import read_words_of_document
from core.text import letters_of, line_marks, paws
from core.text.contents import ContentsKey, ContentsKeyError, find_role_of_key, format_contents_key
from core.word_boundary import IjamMode, WordBoundaryInput, WordInput, detect_words
from core.word_boundary.calibration import COUNT_WEIGHT, FUSION_DISCOUNT
from core.word_boundary.engine import detect_prepared
from core.word_boundary.habits import HabitCounts, chance_of_touching
from core.word_boundary.ink import attach_marks
from core.word_boundary.library import Library
from core.word_boundary.results import InkComponent, WordLine
from quran.services import words as words_service

logger = logging.getLogger(__name__)

Doc = dict[str, Any]

#: The contested band of ``body_score``: measured bimodal with an empty gap at 7-9
#: (see ``core.word_boundary.calibration``), so a blob in here is the evidence's own
#: admission that it cannot say.
UNCERTAIN_SCORES = range(6, 10)
#: How far an edge may move before the evaluation counts it as corrected, in page px.
EDGE_TOLERANCE = 3
#: A blob stands for at most this many PAWs. Generous; it only catches nonsense.
MAX_PAWS = 8
#: A small waw or ya on the line is at most this share of the line's typical body's
#: area. Those confirmed on the first mushaf's pages 3-10 ran 0.12-0.27; the ink next
#: to them, when it was a letter, 0.5 and up. It picks which blob the text means, never
#: whether one is there — the text says that.
SMALL_LETTER_AREA = 0.4
#: The engine's doubts about a blob that an answer from the examples or the text settles.
ENGINE_DOUBTS = ("uncertain", "search-override", "ambiguous")
#: The mode of a draft read with the library's answers priced in. Drafts read before
#: learning always applied say "shadow" (or "experimental", when it was opted into); a
#: realign prices them all the same.
LEARNED = "learned"


def find_review_of_page(mushaf: Mushaf, page: int) -> CalibrationReview | None:
    return CalibrationReview.objects.filter(mushaf=mushaf, page_number=page).first()


def does_mushaf_follow_the_text(mushaf: Mushaf) -> bool:
    """Whether the loaded text's marks are this mushaf's to be checked against.

    There is one text, and it is Hafs's: another riwaya reads other harakat, other small
    letters, other pauses, so for a mushaf printed in one the text's word on its marks
    would be wrong where it is surest. Its rules — the small letters' locks, the types
    the text names, each word's check — stand aside there, and the examples alone guess.
    """
    rawi = mushaf.rawi
    return rawi is not None and rawi.name.lower() == "hafs"


# ---------------------------------------------------------------------------
# Short words: what a missing piece costs, from the hand's habits
# ---------------------------------------------------------------------------
def price_short_words(stream: list[Doc], habits: HabitCounts) -> dict[int, int]:
    """What a missing PAW costs each word: COUNT_WEIGHT, less FUSION_DISCOUNT times the
    chance that one of its joins is printed touching — by the word's own record, its
    letters', or every join's (``core.word_boundary.habits``). إلا, touching five times
    in five, pays about half; a word whose joins never touch pays the full price."""
    weights: dict[int, int] = {}
    for word in stream:
        letters, pieces = letters_of(word["text"]), paws(word["text"])
        chances = [chance_of_touching(habits, letters, pieces, join) for join in range(len(pieces) - 1)]
        likely = 1 - math.prod(1 - chance for chance in chances)
        weights[word["id"]] = round(COUNT_WEIGHT - FUSION_DISCOUNT * likely)
    return weights


# ---------------------------------------------------------------------------
# Reading a page
# ---------------------------------------------------------------------------
def are_line_snapshots_current(mushaf: Mushaf, rows: list[Doc]) -> bool:
    """Whether every row's snapshot still describes the line it was taken from.

    False once the page is re-processed (new ``Line`` rows), a segment is moved in
    review, an erase stroke is drawn, or a measuring template is re-captured.
    """
    stored = {
        str(s.pk): s for s in CalibrationSnapshot.objects.filter(mushaf=mushaf, pk__in=[r["snapshot_id"] for r in rows])
    }
    for row in rows:
        snapshot = stored.get(row["snapshot_id"])
        if snapshot is None:
            return False
        line = (
            Line.objects.filter(
                page__mushaf=mushaf, page__page_number=snapshot.page_number, line_number=snapshot.line_number
            )
            .select_related("page__mushaf")
            .first()
        )
        if line is None or str(line.pk) != row["line_id"]:
            return False
        if snapshots.source_fingerprint(line) != snapshot.fingerprint:
            return False
    return True


def _attach_urls(mushaf: Mushaf, document: Doc) -> None:
    rows = document.get("lines", []) + document.get("context", [])
    stored = {
        str(s.pk): s for s in CalibrationSnapshot.objects.filter(mushaf=mushaf, pk__in=[r["snapshot_id"] for r in rows])
    }
    for row in rows:
        snapshot = stored.get(row["snapshot_id"])
        if snapshot is not None:
            row["image_url"] = snapshot.image.url
            row["labels_url"] = snapshot.labels.url


def are_context_lines_current(mushaf: Mushaf, rows: list[Doc]) -> bool:
    if not are_line_snapshots_current(mushaf, rows):
        return False
    approved = find_approved_context_rows(mushaf, {row["page_number"] for row in rows})
    return all(
        row.get("approval_fingerprint") == approved.get(row["snapshot_id"], {}).get("approval_fingerprint")
        for row in rows
    )


def page_document(mushaf: Mushaf, page: int) -> Doc:
    """The page's draft as the editor reads it — or an empty document if never processed."""
    review = find_review_of_page(mushaf, page)
    document = copy.deepcopy(review.payload) if review else {}
    document.pop("request", None)
    document.update(
        page=page,
        revision=review.revision if review else 0,
        confirmed_revision=review.confirmed_revision if review else None,
    )
    for key in ("lines", "context", "issues", "stream"):
        document.setdefault(key, [])
    document["library"] = read_library_record(document)
    document.pop("profile", None)
    document["processed"] = bool(document["lines"])
    document["settings"] = serialize_calibration_settings(mushaf)
    _attach_urls(mushaf, document)
    # Stale snapshots stay readable — the reviewer can see what they had — but no
    # longer accept edits: labels only mean something against the current pixels.
    # A draft made before contents keys is read-only the same way, until processed again.
    document["stale"] = bool(document["lines"]) and (
        not is_document_current(document) or not are_line_snapshots_current(mushaf, document["lines"])
    )
    # A neighbouring line changed: the page can still be edited, saved and confirmed,
    # but not read again until it is processed again — which keeps its decisions.
    document["context_stale"] = (
        bool(document["lines"]) and not document["stale"] and not are_context_lines_current(mushaf, document["context"])
    )
    return document


def page_states(mushaf: Mushaf) -> list[Doc]:
    """Every page that has a calibration review, and how far it has got."""
    return [
        {
            "page": review.page_number,
            "revision": review.revision,
            "confirmed_revision": review.confirmed_revision,
            "processed": bool(review.payload.get("lines")),
        }
        for review in CalibrationReview.objects.filter(mushaf=mushaf).order_by("page_number")
    ]


# ---------------------------------------------------------------------------
# Processing a page
# ---------------------------------------------------------------------------
def find_aya_span_of_page(mushaf: Mushaf, page_number: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """The first and last aya printed on the page — the span that covers it.

    Those ayat may start on the page before and end on the page after; the lines
    there are read as context, never saved. A page whose segments are not all
    numbered cannot be addressed at all, and is refused rather than guessed.
    """
    page = Page.objects.filter(mushaf=mushaf, page_number=page_number).first()
    if page is None:
        refuse_request("not_found", 404, page=page_number)
    if not page.reviewed:
        refuse_request("not_reviewed", 422, page=page_number)
    rows = list(
        Segment.objects.filter(line__page=page, line__type=LineTypeChoices.TEXT)
        .order_by("line__line_number", "segment_order")
        .values_list("line__sura_id", "aya_number")
    )
    numbered = [(sura, aya) for sura, aya in rows if sura is not None and aya is not None]
    if not rows or len(numbered) != len(rows):
        refuse_request("not_numbered", 422, page=page_number)
    return numbered[0], numbered[-1]


def _span_lines(mushaf: Mushaf, start: tuple[int, int], end: tuple[int, int]) -> list[Line]:
    first = line_images.locate_aya_segment(mushaf, *start).line
    last = line_images.locate_aya_segment(mushaf, *end, last=True).line
    candidates = (
        Line.objects.filter(
            page__mushaf=mushaf,
            type=LineTypeChoices.TEXT,
            page__page_number__gte=first.page.page_number,
            page__page_number__lte=last.page.page_number,
        )
        .select_related("page__mushaf")
        .prefetch_related("segments", "erase_strokes")
        .order_by("page__page_number", "line_number")
    )
    low, high = (first.page.page_number, first.line_number), (last.page.page_number, last.line_number)
    return [line for line in candidates if low <= (line.page.page_number, line.line_number) <= high]


def read_text_role(raw: Doc) -> str:
    return "body" if raw["preferred"] == "body" else "mark"


def build_blank_row(snapshot: CalibrationSnapshot, line: Line, library: Library, *, readonly: bool) -> Doc:
    """A line as the engine first sees it: every blob with its evidence, nothing decided.

    Each text blob carries calibration's *proposal* — body or mark, from the library,
    with how sure it is; nothing when the library does not yet know both letters and
    marks. The reading prices it (:func:`constrain_blob_to_decisions`).
    """
    data = snapshot.metadata
    ornaments = {ident for group in data["separators"] for ident in group}
    rings = snapshots.find_ornament_rings(data)
    symbols = {ident for _, group in data["symbols"] for ident in group}
    features = snapshots.blob_features(snapshot) if library.can_propose and not readonly else {}
    ox, oy = data["bbox"]["x"] + data["offset_x"], data["bbox"]["y"] + data["offset_y"]
    text = [
        raw["label"]
        for raw in data["blobs"]
        if raw["label"] not in ornaments and raw["label"] not in symbols and raw["label"] in features
    ]
    proposals = dict(zip(text, library.roles_of([features[ident] for ident in text]), strict=True))
    blobs = []
    for raw in data["blobs"]:
        ident = raw["label"]
        role = "ornament" if ident in ornaments else "symbol" if ident in symbols else read_text_role(raw)
        proposal: Doc = proposals.get(ident, {})
        blobs.append(
            {
                "id": ident,
                "x": raw["x"] + ox,
                "y": raw["y"] + oy,
                "w": raw["w"],
                "h": raw["h"],
                "area": raw["area"],
                "body_score": raw["body_score"],
                "role": role,
                "initial_role": role,
                "decided": None,
                "reading": None,
                "contents": None,
                "ownership_explicit": False,
                "flag": "",
                "allocations": [],
                "attention": [],
                "decision_source": "search",
                "proposed_role": proposal.get("role"),
                "proposal": proposal,
                # Which of an ornament's pieces is its ring, which never becomes text.
                **({"ring": ident in rings} if ident in ornaments else {}),
            }
        )
    return {
        "snapshot_id": str(snapshot.pk),
        "line_id": str(line.pk),
        "page_number": snapshot.page_number,
        "line_number": snapshot.line_number,
        "bbox": data["bbox"],
        "band": [n + oy for n in data["band"]],
        "readonly": readonly,
        "approved": False,
        "status": None,
        "reason": None,
        "blobs": blobs,
        "words": [],
    }


def find_approved_context_rows(mushaf: Mushaf, pages: set[int]) -> dict[str, Doc]:
    """Rows of *confirmed* neighbouring pages, by snapshot id — the approved context.

    Only confirmed ones: a neighbour's draft is somebody's work in progress, and
    treating it as settled would let one unfinished page constrain another.
    """
    found: dict[str, Doc] = {}
    for review in CalibrationReview.objects.filter(
        mushaf=mushaf, page_number__in=pages, confirmed_revision__isnull=False
    ):
        revision = find_confirmed_revision_of_review(review)
        if revision is None:
            continue
        for row in revision.payload.get("lines", []):
            # Content-based so unchanged approvals and gallery copies stay valid. An
            # erase is named only where there is one, so approvals stored before it
            # existed keep their fingerprints.
            fingerprint = snapshots.digest_json(
                {
                    "blobs": [
                        {key: blob.get(key) for key in ("id", "role", "allocations")}
                        | ({"erased": True} if blob.get("erased") else {})
                        for blob in row["blobs"]
                    ],
                    "words": row["words"],
                }
            )
            found[row["snapshot_id"]] = {**row, "approval_fingerprint": fingerprint}
    return found


def make_fresh_draft_of_page(
    mushaf: Mushaf,
    page: int,
    *,
    expected_revision: int,
    user: User | None = None,
    progress: Any = None,
    cancelled: Any = None,
) -> bool:
    """Measure, predict and align one page, and store it as a fresh draft.

    Returns False when cancelled before storing anything. The engine's own reading
    at this moment — with calibration's proposals beside it, not applied — is also
    written as an immutable ``processed`` revision: the prediction record. It is what
    the evaluation compares the eventual confirmation against, so it is taken before
    anything a person did is put back on the page — the decisions carried from an
    earlier draft — and never touched afterwards. Beside it
    goes the draft as its reviewer first sees it (:func:`_shown`), so a report can say
    what they corrected.
    """
    start, end = find_aya_span_of_page(mushaf, page)
    system = word_inputs.counting_system_for(mushaf)
    stream = words_service.word_stream(system, start=start, end=end)
    lines = _span_lines(mushaf, start, end)
    earlier = find_review_of_page(mushaf, page)
    # A page already confirmed is read without its own shapes, so its first guesses
    # stay an honest test of the other pages.
    hid_own_page = earlier is not None and earlier.confirmed_revision is not None
    current = load_current_set(mushaf, hiding_page=page if hid_own_page else None)
    library = current.library
    templates = snapshots.Templates.load_for_mushaf(mushaf)
    approved = find_approved_context_rows(mushaf, {line.page.page_number for line in lines} - {page})
    before = {row["snapshot_id"]: row for row in (earlier.payload.get("lines", []) if earlier else [])}

    rendered: dict[Any, Any] = {}
    rows: list[Doc] = []
    for index, line in enumerate(lines, start=1):
        if cancelled is not None and cancelled():
            return False
        if line.page_id not in rendered:
            rendered[line.page_id] = line_images.render_mushaf_page(mushaf, line.page)
        snapshot = snapshots.snapshot_line(mushaf, line, rendered[line.page_id], templates)
        readonly = line.page.page_number != page
        if readonly and str(snapshot.pk) in approved:
            row = make_row_a_constraint(copy.deepcopy(approved[str(snapshot.pk)]))
        else:
            row = build_blank_row(snapshot, line, library, readonly=readonly)
        rows.append(row)
        if progress is not None:
            progress(index)

    document: Doc = {
        "format": DOCUMENT_FORMAT,
        "page": page,
        "start": list(start),
        "end": list(end),
        "stream": [asdict(word) for word in stream],
        "library": describe_library_for_draft(
            current.library_row,
            library,
            [
                revision.review.page_number
                for revision in find_confirmed_revisions(mushaf)
                if not (hid_own_page and revision.review.page_number == page)
            ],
            hid_own_page=hid_own_page,
            mode="shadow",
        ),
        "lines": [row for row in rows if not row["readonly"]],
        "context": [row for row in rows if row["readonly"]],
        "issues": [],
    }

    def alive() -> None:
        # The readings below run for a while without a line to count: say so between
        # them, or a page in a long batch looks like a worker that died.
        if progress is not None:
            progress(len(lines))

    document = align_document(mushaf, document, text_locks=False)
    alive()
    prediction = build_revision_record(document, context=True)
    # What the text says about the ink that reading put on the line — its small waw
    # and ya — goes on the draft, never on the prediction record.
    reread = _place_text_locks(document) if does_mushaf_follow_the_text(mushaf) else set()
    # Keep the canonical, unlocked prediction immutable for honest comparisons; the
    # draft is that reading again with the library's answers priced in.
    document["library"]["mode"] = LEARNED
    if library.examples or reread:
        document = align_document(mushaf, document, calibration_locks=True)
    alive()

    # The draft: that reading, with what people already decided put back on it.
    if carry_decisions_to_draft(document, before):
        document = align_document(mushaf, document, calibration_locks=True)
    read_words_of_draft(mushaf, document)
    alive()
    shown = describe_draft_as_shown(document)
    frozen = record_frozen_engine_reading(mushaf, page, start, end, user)
    if cancelled is not None and cancelled():
        return False

    with transaction.atomic():
        review, _ = CalibrationReview.objects.select_for_update().get_or_create(mushaf=mushaf, page_number=page)
        if review.revision != expected_revision:
            refuse_request("stale_revision")
        review.revision += 1
        document["processed_revision"] = review.revision
        review.payload = document
        review.save(update_fields=["revision", "payload", "updated_at"])
        CalibrationRevision.objects.create(
            review=review,
            number=review.revision,
            kind=CalibrationRevisionKind.PROCESSED,
            payload={**prediction, "frozen": frozen, "shown": shown},
        )
        activity.emit(
            mushaf,
            ActivityTypeChoices.CALIBRATION_PROCESSED,
            {"page_number": page, "revision": review.revision, "library_version": current.library_row.version},
            actor=user,
        )
    return True


def carry_decisions_to_draft(document: Doc, before: dict[str, Doc]) -> bool:
    """Put an earlier draft's decisions back on the lines that did not change.

    A line whose sources are unchanged keeps its snapshot, and so its blob ids: what
    the reviewer decided about blob 23 still means blob 23. A changed line has a new
    snapshot and starts over — its old labels described other pixels. Allocations
    outside the new span are dropped with the span. Words are not carried: their
    boxes come from the ink, which the next reading gives them.

    Returns whether anything was carried.
    """
    stream = {word["id"] for word in document["stream"]}
    carried = False
    for row in document["lines"]:
        old = before.get(row["snapshot_id"])
        if old is None:
            continue
        kept = {blob["id"]: blob for blob in old["blobs"]}
        for blob in row["blobs"]:
            earlier = kept.get(blob["id"])
            if earlier is None:
                continue
            blob["flag"] = earlier.get("flag", "")
            # A symbol a person called text is text again on the same pixels; an
            # ornament never took a decision to carry.
            allowed = find_roles_allowed_for_blob(blob)
            if earlier.get("decided") and earlier["role"] in allowed:
                write_decided(blob, read_decided_key(earlier))
                if is_role_decided(blob):
                    blob["decision_source"] = "human"
                carried = True
            allocations = [a for a in earlier.get("allocations") or [] if a["word_id"] in stream]
            if (
                blob["role"] in TEXT_ROLES
                and earlier.get("ownership_explicit")
                and (allocations or not earlier.get("allocations"))
            ):
                blob.update(ownership_explicit=True, allocations=allocations)
                carried = True
                if earlier.get("cut"):
                    # The same pixels, so the same pieces. The reading these decisions
                    # go into ends in ``_box_words``, which drops the cut if the span
                    # took one of its words away.
                    blob["cut"] = copy.deepcopy(earlier["cut"])
            if "erased" in earlier and blob["role"] in TEXT_ROLES:
                # The same pixels, so the same noise: the erase holds, and so does the
                # mark of a blob erased once and restored, which the export looks for.
                blob["erased"] = bool(earlier["erased"])
                if blob["erased"]:
                    erase_draft_blob(blob)
                    carried = True
    return carried


def make_row_a_constraint(row: Doc) -> Doc:
    """An approved neighbouring row, as fixed context for this page's alignment.

    The page was confirmed whole, so every role on it is a human decision and every
    allocation a human assignment — the alignment must read around them, not
    re-read them.
    """
    row["readonly"] = True
    row["approved"] = True
    for blob in row["blobs"]:
        if blob["role"] in TEXT_ROLES:
            write_decided(blob, find_contents_of_blob(blob))
            blob["ownership_explicit"] = bool(blob["allocations"])
    return row


def build_revision_record(document: Doc, *, context: bool = False) -> Doc:
    """The part of a document an immutable revision keeps.

    An approval keeps only its own page: the context lines were never approved.
    The prediction record keeps them too, because re-reading the page later — the
    evaluation's calibrated result — needs the ayat's other lines to read it the
    same way it was read the first time.
    """
    dropped = ("request",) if context else ("context", "request")
    return {key: copy.deepcopy(value) for key, value in document.items() if key not in dropped}


#: The engine's doubts about a role, which a person's decision on the blob settles —
#: the editor's ``activeAttention`` drops the same ones.
ROLE_FLAGS = ("uncertain", "ambiguous", "search-override", "calibration-disagreement", "released-lock")


def is_blob_asking_for_look(blob: Doc) -> bool:
    """Whether the editor asks for a look at this blob, as its ``needsLook`` decides."""
    decided = is_role_decided(blob) or blob.get("ownership_explicit")
    flags = [flag for flag in blob.get("attention", []) if not (decided and flag in ROLE_FLAGS)]
    return bool(flags) or blob.get("flag") == "uncertain"


def describe_draft_as_shown(document: Doc) -> Doc:
    """The draft as its reviewer first sees it, compactly: each blob's role and what it
    holds, whether a person decided it, whether it asks for a look, and each word's
    edges.

    The prediction record is the engine's reading before the page's own locks, the
    text's types and earlier decisions are put on it; what a reviewer then corrects is
    this. Kept beside the prediction so ``manage.py calibration_report`` can say what
    was corrected — never read back as a reading.
    """
    lines = []
    for row in document["lines"]:
        lines.append(
            {
                "snapshot_id": row["snapshot_id"],
                "line_number": row["line_number"],
                "blobs": {
                    str(blob["id"]): {
                        "role": blob["role"],
                        "contents": blob.get("reading"),
                        "decided": bool(blob.get("decided")),
                        "text_lock": bool(blob.get("text_role")),
                        "look": is_blob_asking_for_look(blob),
                    }
                    for blob in row["blobs"]
                    if not blob.get("erased")
                },
                "words": [[word["word_id"], word["start_x"], word["end_x"]] for word in row["words"]],
            }
        )
    return {"lines": lines}


def record_frozen_engine_reading(
    mushaf: Mushaf, page: int, start: tuple[int, int], end: tuple[int, int], user: User | None
) -> Doc:
    """What the frozen engine, on its own cropped-line path, makes of the same span.

    The first of the three results the evaluation lays side by side — frozen,
    full-line without locks, full-line with locks — kept in page coordinates so it
    compares with the other two directly. Only this page's lines are kept.
    """
    try:
        legacy = word_inputs.prepare_engine_input(mushaf.id, user=user, start=start, end=end)
        result = detect_words(legacy.source)
    except Exception:  # an evaluation aid must never cost the reviewer their page
        logger.exception("Frozen-engine record failed for page %s", page)
        return {"lines": [], "error": True}
    lines = []
    for outcome, placed in zip(result.lines, legacy.placements, strict=True):
        if placed.line.page.page_number != page:
            continue
        lines.append(
            {
                "page_number": page,
                "line_number": placed.line.line_number,
                "status": outcome.status,
                "reason": outcome.reason,
                "words": [
                    {
                        "word_id": box.word_id,
                        "start_x": box.right + placed.origin_x,
                        "end_x": box.end_x + placed.origin_x,
                    }
                    for box in outcome.words
                ],
            }
        )
    return {"lines": lines}


# ---------------------------------------------------------------------------
# Aligning a document
# ---------------------------------------------------------------------------
def align_document(
    mushaf: Mushaf,
    document: Doc,
    *,
    calibration_locks: bool = False,
    affected_ayas: set[str] | None = None,
    text_locks: bool = True,
) -> Doc:
    """Re-read the document's span under every decision already made on it.

    Human roles and assignments are hard constraints. With ``calibration_locks``,
    calibration's proposals price each blob's roles by how sure the library is (see
    :func:`constrain_blob_to_decisions`) — as every draft is read; only the prediction record is read
    without them.

    With ``text_locks`` the text's own word is added: the small waw and ya it puts on
    the writing line are locked as marks (:func:`_place_text_locks`), provisionally,
    like calibration's. Where the reading then puts one somewhere the locks did not
    expect, the span is read once more under the corrected locks. Only for a mushaf
    that follows the text (:func:`does_mushaf_follow_the_text`).
    """
    text_locks = text_locks and does_mushaf_follow_the_text(mushaf)
    result = read_span_once(
        mushaf, document, calibration_locks=calibration_locks, affected_ayas=affected_ayas, text_locks=text_locks
    )
    if not text_locks or affected_ayas == set():
        return result
    moved = _place_text_locks(result)
    if not moved:
        return result
    scope = None if affected_ayas is None else set(affected_ayas) | moved
    return read_span_once(mushaf, result, calibration_locks=calibration_locks, affected_ayas=scope, text_locks=True)


def read_span_once(
    mushaf: Mushaf,
    document: Doc,
    *,
    calibration_locks: bool,
    affected_ayas: set[str] | None,
    text_locks: bool,
) -> Doc:
    """One reading of the document's span — see :func:`align_document`.

    Words printed touching across a word break are read as one — see
    :func:`_fused_units`.

    ``affected_ayas`` scopes a preview to what the reviewer edited: the page is
    read whole — the search needs its neighbours — but the new reading is taken
    only for those ayat, and for any aya whose ink it passes to or from them
    (:func:`_changed_ayas`). Everything else keeps the draft's state.

    Returns a new document; the one passed in is not modified.
    """
    result = copy.deepcopy(document)
    if affected_ayas == set():
        return result
    rows = sorted(result["lines"] + result["context"], key=lambda row: (row["page_number"], row["line_number"]))
    stored = {
        str(s.pk): s
        for s in CalibrationSnapshot.objects.filter(mushaf=mushaf, pk__in=[row["snapshot_id"] for row in rows])
    }
    start = (int(result["start"][0]), int(result["start"][1]))
    end = (int(result["end"][0]), int(result["end"][1]))
    units = _fused_units(rows, result["stream"])
    unit_of = {member: head for head, members in units.items() for member in members}
    # Learned, like the library's prices: where this mushaf prints letters touching.
    weights = (
        price_short_words(result["stream"], load_mushaf_habits(find_current_set(mushaf))) if calibration_locks else {}
    )

    images, inks, cut_by_row = [], [], []
    for row in rows:
        image, ink = snapshots.load_measured_line(stored[row["snapshot_id"]])
        put_structure_back_into_text(ink, find_structure_taken_as_text(row))
        cut = set(snapshots.select_span(ink, stored[row["snapshot_id"]].metadata, start, end))
        erased = {blob["id"] for blob in row["blobs"] if blob.get("erased")}
        if erased:
            take_erased_blobs_out_of_ink(ink, erased)
            cut -= erased
        decided = {blob["id"]: blob for blob in row["blobs"]}
        for blob in ink.components:
            edited = decided.get(blob.label)
            if edited is None:
                continue
            constrain_blob_to_decisions(
                blob, edited, unit_of, calibration_locks=calibration_locks, text_locks=text_locks
            )
        images.append(image)
        inks.append(ink)
        cut_by_row.append(cut)
    if calibration_locks:
        # Pins, and pieces printed as one: what the library knows, as prices.
        span_keys = list_span_keys(result["stream"])
        price_blobs_by_library_keys(
            list(zip(rows, inks, strict=True)),
            stored,
            result["stream"],
            load_library_for_keys(mushaf, {format_contents_key(key) for key in span_keys}).library,
        )

    original = {word["id"]: word for word in result["stream"]}
    stream = []
    for word in result["stream"]:
        head = unit_of.get(word["id"])
        if head is None:
            stream.append(_word(word, weights.get(word["id"], COUNT_WEIGHT)))
        elif head == word["id"]:
            members = units[head]
            stream.append(
                _unit([original[member] for member in members], min(weights.get(m, COUNT_WEIGHT) for m in members))
            )
    source = WordBoundaryInput(lines=images, words=stream, ijam=cast(IjamMode, mushaf.ijam_mode))
    aligned = detect_prepared(source, inks)

    # Where the reading put each word, over every line at once: a word it moved to
    # another line is not missing from the one it left.
    placed = {
        member
        for outcome in aligned.lines
        for box in outcome.words
        if box.word_id is not None
        for member in units.get(box.word_id, [box.word_id])
    }
    readings: list[tuple[Doc, Doc, WordLine]] = []
    for row, outcome, ink, cut in zip(rows, aligned.lines, inks, cut_by_row, strict=True):
        if row.get("approved"):
            continue
        fresh = copy.deepcopy(row)
        apply_reading_to_row(fresh, outcome, ink, cut, original, units, placed)
        readings.append((row, fresh, outcome))

    scope = None if affected_ayas is None else _changed_ayas(readings, affected_ayas, original)
    issues: list[str] = []
    for row, fresh, outcome in readings:
        taken = fresh if scope is None else _within(row, fresh, scope, original)
        if taken is row:
            continue
        row.clear()
        row.update(taken)
        if outcome.status != "exact" and not row["readonly"]:
            issues.append(outcome.reason or outcome.status)
    result["issues"] = sorted(set(issues))
    tied = {row["snapshot_id"] for row, _, outcome in readings if outcome.end_sequences > 1}
    result["shortages"] = _shortages(result, tied)
    return result


def take_erased_blobs_out_of_ink(ink: Any, erased: set[int]) -> None:
    """Take the blobs a person erased off a line's ink, as ``select_span`` takes those
    outside the span: the engine reads the components it is handed and nothing else,
    so erased ink is never placed, counted or given to a word. In place."""
    ink.components = [blob for blob in ink.components if blob.label not in erased]
    ink.bodies = [blob for blob in ink.bodies if blob.label not in erased]
    ink.marks = [blob for blob in ink.marks if blob.label not in erased]


def erase_draft_blob(blob: Doc) -> None:
    """A draft blob a person erased: noise the line's cutting and cleaning left, not ink
    of the text. In place. It belongs to no word, has no type and asks for no look; the
    reading never sees it (:func:`take_erased_blobs_out_of_ink`) and the line PNG is exported without it
    (:func:`erased_ink`). Its role stays as it was, for a restore."""
    blob.update(erased=True, allocations=[], ownership_explicit=False, flag="", attention=[])
    for key in ("text_role", "text_word", "text_type", "cut"):
        blob.pop(key, None)


def _shortages(document: Doc, tied: set[str]) -> list[Doc]:
    """Every aya of the page the reading left with fewer PAWs than its words spell.

    Two PAWs printed touching make one blob, so an aya with a touching pair comes up
    short — and is flagged here rather than made up by reading a mark as a letter. Each
    names the words that came up short (where the reading put the shortage, guided by
    the joins likely to touch) and whether that place is ``certain``: not when a line
    of the aya had equal-cost readings, which may have put it in another word.

    Only ayat whose every word the reading placed: an unplaced word is a line that
    failed to read, which says so itself.
    """
    stream = document["stream"]
    taken: Counter[int] = Counter()
    rows_of: dict[int, set[str]] = defaultdict(set)
    for row in document["lines"] + document["context"]:
        for blob in row["blobs"]:
            if blob["role"] == "body":
                for allocation in blob.get("allocations") or []:
                    taken[allocation["word_id"]] += allocation["paws"]
        for word in row["words"]:
            if word["word_id"] is not None:
                rows_of[word["word_id"]].add(row["snapshot_id"])
    own = {word["word_id"] for row in document["lines"] for word in row["words"] if word["word_id"] is not None}
    shortages = []
    for aya in dict.fromkeys(word["aya"] for word in stream if word["id"] in own):
        members = [word for word in stream if word["aya"] == aya]
        if any(word["id"] not in rows_of for word in members):
            continue
        short = sum(word["paws"] for word in members) - sum(taken[word["id"]] for word in members)
        if short <= 0:
            continue
        shortages.append(
            {
                "aya": aya,
                "short": short,
                "words": [word["id"] for word in members if taken[word["id"]] < word["paws"]],
                "certain": not any(rows_of[word["id"]] & tied for word in members),
            }
        )
    return shortages


def _owner_ayas(blob: Doc, original: dict[int, Doc]) -> set[str]:
    return {original[a["word_id"]]["aya"] for a in blob.get("allocations") or [] if a["word_id"] in original}


def _changed_ayas(readings: list[tuple[Doc, Doc, WordLine]], edited: set[str], original: dict[int, Doc]) -> set[str]:
    """The ayat an edit actually changes: the ones it names, and — transitively —
    any aya the new reading passes ink to or from one of them.

    Ink changing hands links the ayat on both sides: a word of an edited aya that
    now takes a blob away from a neighbouring aya's word has changed that word too,
    and taking the new reading for one side only would leave the blob counted by
    both, or by neither. Ink moving between two ayat nobody edited links nothing.
    """
    links: list[set[str]] = []
    for before, after, _ in readings:
        old = {blob["id"]: blob for blob in before["blobs"]}
        for blob in after["blobs"]:
            was, now = _owner_ayas(old[blob["id"]], original), _owner_ayas(blob, original)
            if was != now:
                links.append(was | now)
    scope = set(edited)
    grown = True
    while grown:
        grown = False
        for group in links:
            if group & scope and not group <= scope:
                scope |= group
                grown = True
    return scope


def _takes_new(before: Doc, after: Doc, rows: tuple[Doc, Doc], scope: set[str], original: dict[int, Doc]) -> bool:
    """Whether one blob takes the new reading: when an aya in scope owns it, before
    or after. Ink nobody owns either way belongs with the words around it."""
    owners = _owner_ayas(before, original) | _owner_ayas(after, original)
    if owners:
        return bool(owners & scope)
    return bool((_blob_ayas(before, rows[0], original) | _blob_ayas(after, rows[1], original)) & scope)


def _within(before: Doc, after: Doc, scope: set[str], original: dict[int, Doc]) -> Doc:
    """One line with the new reading taken for the ayat in scope, and kept for the rest.

    A line takes part if it held a word of those ayat before, holds one now — a word
    the reading moved onto this line must land here — or has ink they own. Returns
    ``before`` itself when the line takes no part.
    """
    old = {blob["id"]: blob for blob in before["blobs"]}
    fresh = [_takes_new(old[blob["id"]], blob, (before, after), scope, original) for blob in after["blobs"]]
    labelled = [word for word in before["words"] + after["words"] if word["word_id"] is not None]
    if not any(fresh) and not any(word["aya"] in scope for word in labelled):
        return before
    merged = copy.deepcopy(after)
    # Unrelated ayat keep exactly what the draft had.
    merged["blobs"] = [blob if new else old[blob["id"]] for blob, new in zip(after["blobs"], fresh, strict=True)]
    merged["words"] = _in_reading_order(
        [word for word in after["words"] if word["aya"] in scope]
        + [word for word in before["words"] if word["aya"] not in scope]
    )
    _box_words(merged)  # each box from the ink the merged line gives its word
    return merged


def _word(raw: Doc, short_weight: int = COUNT_WEIGHT) -> WordInput:
    return WordInput(
        text=raw["text"],
        paws=raw["paws"],
        ijam_above=raw["ijam_above"],
        ijam_below=raw["ijam_below"],
        aya=raw["aya"],
        id=raw["id"],
        short_weight=short_weight,
        pieces=tuple(paws(raw["text"])),
    )


def _fused_units(rows: list[Doc], stream: list[Doc]) -> dict[int, list[int]]:
    """Words printed touching across a word break, as the engine has to see them.

    A body the reviewer gave to two words is one blob holding the end of one word
    and the start of the next. The engine puts each blob in one word, and every word
    needs a body of its own — so a word whose whole ink is that shared blob (في, لا,
    any one-PAW word) could never be placed. The words a shared blob joins are read
    as a single *unit* instead, their PAWs and dots added up, and split again at the
    shared blob afterwards (:func:`apply_reading_to_row`). Chains join: blobs shared by
    words 4-5 and by 5-6 make one unit of 4, 5 and 6.

    Only runs of consecutive words in one aya — the only ones ink can join — are
    kept; ``merge_blob_edit`` refuses anything else before it gets here.

    Returns each unit's first word id → its word ids, in reading order.
    """
    position = {word["id"]: index for index, word in enumerate(stream)}
    aya = {word["id"]: word["aya"] for word in stream}
    parent: dict[int, int] = {}

    def root(ident: int) -> int:
        while parent.setdefault(ident, ident) != ident:
            parent[ident] = parent[parent[ident]]
            ident = parent[ident]
        return ident

    for row in rows:
        for blob in row["blobs"]:
            ids = [allocation["word_id"] for allocation in blob.get("allocations") or []]
            if not (blob.get("ownership_explicit") and blob["role"] == "body" and len(ids) > 1):
                continue
            if any(ident not in position for ident in ids):
                continue
            for other in ids[1:]:
                parent[root(other)] = root(ids[0])

    grouped: dict[int, list[int]] = {}
    for ident in list(parent):
        grouped.setdefault(root(ident), []).append(ident)
    units = {}
    for members in grouped.values():
        members.sort(key=position.__getitem__)
        places = [position[member] for member in members]
        consecutive = places == list(range(places[0], places[0] + len(places)))
        if len(members) > 1 and consecutive and len({aya[member] for member in members}) == 1:
            units[members[0]] = members
    return units


def _unit(members: list[Doc], short_weight: int = COUNT_WEIGHT) -> WordInput:
    """Consecutive words the engine is to read as one: everything they predict, added."""
    return WordInput(
        text=" ".join(member["text"] for member in members),
        paws=sum(member["paws"] for member in members),
        ijam_above=sum(member["ijam_above"] for member in members),
        ijam_below=sum(member["ijam_below"] for member in members),
        aya=members[0]["aya"],
        id=members[0]["id"],
        short_weight=short_weight,
        pieces=tuple(piece for member in members for piece in paws(member["text"])),
    )


def constrain_blob_to_decisions(
    blob: Any, edited: Doc, unit_of: dict[int, int], *, calibration_locks: bool, text_locks: bool = True
) -> None:
    """Carry one blob's decisions onto the engine's ``Blob``.

    A body given to words is placed in them and counts exactly the PAWs it was given
    — all of them together when it is shared by two words, since those two are one
    unit to the engine (see :func:`_fused_units`).

    A person's decision is a hard lock. The text's is provisional: the engine knows
    it as a "calibration" lock, which it releases aya by aya when it leaves an aya
    unreadable. Calibration's — the library's answer, with ``calibration_locks`` — is
    no lock at all but a *price*: reading the blob against
    the library costs as much as the library is sure (``Blob.library_*``), so a sure
    answer outweighs a missing PAW and an unsure one bends. The text outranks it —
    the library cannot tell a small waw from a waw, and the text names every one.
    """
    proposal = edited.get("proposal") or {}
    if calibration_locks and edited.get("proposed_role") in TEXT_ROLES:
        blob.library_role = edited["proposed_role"]
        blob.library_confidence = float(proposal.get("confidence") or 0.0)
    if (is_role_decided(edited) or edited.get("ownership_explicit")) and edited["role"] in TEXT_ROLES:
        blob.locked_role = edited["role"]
        blob.lock_source = "human"
    elif text_locks and edited.get("text_role") in TEXT_ROLES:
        blob.locked_role = edited["text_role"]
        blob.lock_source = "calibration"
    count = find_decided_paws(edited)
    if count:
        # The letters a person spelled: that many pieces, whoever they go to.
        blob.paw_count = count
        blob.locked_role = "body"
        blob.lock_source = "human"
    if edited.get("flag") == "broken" and edited["role"] == "body":
        # A broken piece of a letter, read with the piece it belongs to: none of its own.
        blob.paw_count = 0
        blob.locked_role = "body"
        blob.lock_source = "human"
    allocations = edited.get("allocations") or []
    if not (edited.get("ownership_explicit") and edited["role"] == "body" and allocations):
        return
    first = min(allocation["word_id"] for allocation in allocations)
    blob.assigned_word_id = unit_of.get(first, first)
    blob.paw_count = sum(allocation["paws"] for allocation in allocations)
    blob.locked_role = "body"
    blob.lock_source = "human"


def _split_unit(components: list[int], members: list[int], blobs: dict[int, Doc]) -> dict[int, int]:
    """Give each blob of a fused unit to the member word it belongs to.

    Read right to left, a unit's blobs are its first word's up to the blob it shares
    with the second, then the second's up to the next shared blob, and so on. The
    shared blobs themselves are left out: their allocations are the reviewer's.
    """
    owners: dict[int, int] = {}
    at = 0
    placed = [label for label in components if label in blobs]
    for label in sorted(placed, key=lambda label: -(blobs[label]["x"] + blobs[label]["w"])):
        blob = blobs[label]
        shared = {allocation["word_id"] for allocation in blob.get("allocations") or []}
        if blob.get("ownership_explicit") and len(shared) > 1:
            at = max([at, *(index for index, member in enumerate(members) if member in shared)])
            continue
        owners[label] = members[at]
    return owners


def _edges_from_ink(row: Doc, word_id: int) -> tuple[int, int] | None:
    """A word's right and left edge, from its assigned bodies and marks.

    A body shared with other words and cut by a person's knife gives the word the
    extent of its own piece (:mod:`api.services.calibration_cuts`). Uncut, where it is
    shared with the word before — to the right — the word starts inside it, at its
    middle; shared with the word after, it ends there: the cut lies somewhere inside
    that one blob of ink, and its middle is as near as ink alone can say.
    """
    start: int | None = None
    end: int | None = None
    for blob in row["blobs"]:
        ids = [allocation["word_id"] for allocation in blob.get("allocations") or []]
        if blob["role"] not in TEXT_ROLES or word_id not in ids:
            continue
        # Whole pixels, the same arithmetic as the editor's ``edgesFromInk``.
        piece = piece_of_word(blob, word_id) if cut_fits_blob(blob) else None
        if piece is not None:
            right, left = piece["x"] + piece["w"], piece["x"]
        else:
            middle = blob["x"] + blob["w"] // 2
            right = middle if any(ident < word_id for ident in ids) else blob["x"] + blob["w"]
            left = middle if any(ident > word_id for ident in ids) else blob["x"]
        start = right if start is None else max(start, right)
        end = left if end is None else min(end, left)
    if start is None or end is None or start <= end:
        return None
    return start, end


def _box_words(row: Doc) -> None:
    """Every word's box from the ink given to it. In place.

    A word's box spans its bodies *and* its marks (the user's rule, 2026-09-27), and
    nothing else sets it: no edge is placed by hand. A word with no ink keeps the
    edges it had — a box needs numbers; its count says 0 of N. ``shared`` says the
    word holds a body with another word, so one of its edges is inside that body: at
    its middle, or at its piece's edge once a person cut it. A cut whose words or role
    changed under it is dropped first. The editor's ``recalculate`` does the same
    arithmetic.
    """
    drop_cuts_that_no_longer_fit(row)
    for word in row["words"]:
        ident = word["word_id"]
        edges = _edges_from_ink(row, ident)
        if edges is not None:
            word["start_x"], word["end_x"] = edges
        word["shared"] = any(
            blob["role"] == "body" and len(blob.get("allocations") or []) > 1
            for blob in row["blobs"]
            if ident in {allocation["word_id"] for allocation in blob.get("allocations") or []}
        )


def apply_reading_to_row(
    row: Doc,
    outcome: WordLine,
    ink: Any,
    cut: set[int],
    original: dict[int, Doc],
    units: dict[int, list[int]],
    placed: set[int],
) -> None:
    """Write one line's alignment back onto its document row.

    ``placed`` is every word the reading placed anywhere. A word of this row it
    placed nowhere is kept where it was, with its ink — a partial reading is a
    diagnostic, not an instruction to take a reviewer's words away. A word it placed
    on another line has moved, and goes.
    """
    if outcome.status == "unresolved" and row["words"]:
        # Failed alignment is a diagnostic, never a command to erase the draft.
        row.update(status=outcome.status, reason=outcome.reason)
        for blob in row["blobs"]:
            if blob["id"] in outcome.constraint_conflicts:
                blob["attention"] = sorted(set(blob["attention"]) | {"constraint-conflict"})
        return
    ox = row["bbox"]["x"]
    blobs = {blob["id"]: blob for blob in row["blobs"]}
    components: dict[int, InkComponent] = {component.id: component for component in outcome.components}
    owners: dict[int, int] = {}
    for box in outcome.words:
        if box.word_id is None:
            continue
        if box.word_id in units:
            owners.update(_split_unit(list(box.components), units[box.word_id], blobs))
            continue
        for label in box.components:
            owners[label] = box.word_id
    for body, marks in attach_marks(ink).items():
        if body in owners:
            for mark in marks:
                owners.setdefault(mark.label, owners[body])
    conflicts, released = set(outcome.constraint_conflicts), set(outcome.released_locks)
    locked = {blob.label: blob.lock_source for blob in ink.components if blob.locked_role is not None}
    # A role the library priced and the reading kept is calibration's decision.
    priced = {blob.label: blob.library_role for blob in ink.components if blob.library_role is not None}
    # The pieces the library pinned a body to: the word reader says when the reading
    # overruled them (``page_reader.write_word_reading``).
    pins = {blob.label: list(blob.library_key) for blob in ink.components if blob.library_key is not None}
    missing_ids = {word["word_id"] for word in row["words"]} - placed
    here = {
        member for box in outcome.words if box.word_id is not None for member in units.get(box.word_id, [box.word_id])
    }

    for blob in row["blobs"]:
        if blob.get("erased"):
            erase_draft_blob(blob)  # the reading never saw it
            continue
        component = components.get(blob["id"])
        if blob["id"] in pins:
            blob["pin"] = pins[blob["id"]]
        else:
            blob.pop("pin", None)
        retained_missing = any(a["word_id"] in missing_ids for a in blob["allocations"])
        if component is not None and component.role in TEXT_ROLES and not retained_missing:
            # The line search says body or mark; the word reader says what it holds.
            write_reading(blob, SOME_BODY if component.role == "body" else SOME_MARK)
        if not blob.get("ownership_explicit"):
            owner = owners.get(blob["id"])
            # A broken piece of a letter counts none: its piece is its main body's.
            paws = 1 if blob["role"] == "body" and blob.get("flag") != "broken" else 0
            if not retained_missing:
                blob["allocations"] = [{"word_id": owner, "paws": paws}] if owner is not None else []
        blob["decision_source"] = (
            "human"
            if is_role_decided(blob) or locked.get(blob["id"]) == "human"
            else "calibration"
            if locked.get(blob["id"]) == "calibration" or priced.get(blob["id"]) == blob["role"]
            else "search"
        )
        word_id = blob.get("text_word")
        if blob.get("text_role") and locked.get(blob["id"]) == "calibration" and word_id is not None:
            _finish_text_lock(blob, word_id if word_id in here else None)
        blob["attention"] = find_reasons_to_look(blob, component, cut, conflicts, released)

    previous = {word["word_id"]: word for word in row["words"]}
    fresh_words: list[Doc] = []
    for box in outcome.words:
        if box.word_id is None:
            continue
        members = units.get(box.word_id)
        if members is None:
            edges = _edges_from_ink(row, box.word_id) or (box.right + ox, box.end_x + ox)
            fresh_words.append(
                {
                    "word_id": box.word_id,
                    "text": box.text,
                    "aya": box.aya,
                    "expected_paws": original.get(box.word_id, {}).get("paws", box.expected_paws),
                    "start_x": edges[0],
                    "end_x": edges[1],
                    "shared": False,
                }
            )
            continue
        # A unit comes back as one box: each of its words takes its edges from its
        # own ink, and the unit's box where it has none of its own.
        for member in members:
            edges = _edges_from_ink(row, member) or (box.right + ox, box.end_x + ox)
            fresh_words.append(
                {
                    "word_id": member,
                    "text": original[member]["text"],
                    "aya": original[member]["aya"],
                    "expected_paws": original[member]["paws"],
                    "start_x": edges[0],
                    "end_x": edges[1],
                    "shared": True,
                }
            )

    # A word of this row the reading placed nowhere stays, with the ink it kept.
    words = fresh_words + [kept for word_id, kept in previous.items() if word_id in missing_ids]
    if outcome.status == "unresolved" and row["words"] and not words:
        words = row["words"]  # never trade a reviewer's words for nothing
    row["words"] = _in_reading_order(words)
    _box_words(row)
    row["status"] = "partial" if missing_ids else outcome.status
    row["reason"] = "preview-kept-missing-words" if missing_ids else outcome.reason


# ---------------------------------------------------------------------------
# What the text says about the ink: the small waw and ya on the line
# ---------------------------------------------------------------------------
def _place_text_locks(document: Doc) -> set[str]:
    """Lock the ink of every small waw and ya the text puts on the line as a mark. In place.

    ``بِهِۦ``, ``لَهُۥ``: the text names every one — 2,214 in the Quran, all but 30 at
    the end of a word, after its final heh — and the engine calls it a letter: it sits
    on the writing line. Nor can the examples teach it otherwise: squeezed to one size,
    a small waw *is* a waw. So the text decides — :func:`_small_letters` finds the blob
    in the reading as it stands, and it is locked, provisionally, as its word's mark.

    Returns the ayat the new locks change: those of the words whose small letter the
    reading had not already made their mark — empty when there is nothing to read again.
    """
    references = {word["id"]: word for word in document["stream"]}
    moved: set[str] = set()
    for row in document["lines"]:
        if row.get("readonly"):
            continue
        wanted = _small_letters(row, references)
        for blob in row["blobs"]:
            word_id, kind = wanted.get(blob["id"], (None, ""))
            before = blob.get("text_word")
            if word_id is None:
                if before is not None:
                    for key in ("text_role", "text_word", "text_type"):
                        blob.pop(key, None)
                    moved |= _owner_ayas(blob, references)
                    if before in references:
                        moved.add(references[before]["aya"])
                continue
            blob.update(text_role="mark", text_word=word_id, text_type=kind)
            if blob["role"] == "mark" and [a["word_id"] for a in blob["allocations"]] in ([word_id], []):
                _finish_text_lock(blob, word_id)
            else:
                moved |= _owner_ayas(blob, references) | {references[word_id]["aya"]}
    return moved


def _small_letters(row: Doc, references: dict[int, Doc]) -> dict[int, tuple[int, str]]:
    """Which blob of a read row each small waw or ya of its words is printed as.

    It sits on the line just after its letter: the first ink to the left of that
    letter's piece whose middle lies within the writing band, a few pixels away and
    small beside the line's letters. On the first mushaf's confirmed pages every one
    was exactly that; where the text has no small letter, the first ink there is the
    next word's letter, or a mark off the line. Ink a person decided otherwise is left
    alone, and so is a word whose pieces the reading did not give it in full.

    One reading gets it the other way round: the word's last piece handed to the word
    before, and the small letter taken for the piece — the count still closes. Then the
    word's last body is itself small and on the line, nothing small lies beyond it, and
    the body just to its right is another word's: that body is the small letter.

    Returns blob id → the word it belongs to, and which small letter it is.
    """
    texts = [blob for blob in row["blobs"] if blob["role"] in TEXT_ROLES and not blob.get("erased")]
    areas = [blob["area"] for blob in texts if blob["role"] == "body"]
    if not areas:
        return {}
    typical = statistics.median(areas)
    top, bottom = row["band"]
    on_line = [blob for blob in texts if top <= blob["y"] + blob["h"] / 2 <= bottom]
    bodies: dict[int, list[Doc]] = {}
    for blob in texts:
        if blob["role"] == "body":
            for allocation in blob["allocations"]:
                bodies.setdefault(allocation["word_id"], []).append(blob)
    found: dict[int, tuple[int, str]] = {}
    for word in row["words"]:
        ident = word["word_id"]
        if ident is None or ident not in references:
            continue
        text = references[ident]["text"]
        marks = line_marks(text)
        if not marks:
            continue
        pieces = paws(text)
        own = sorted(bodies.get(ident, []), key=lambda blob: -(blob["x"] + blob["w"]))
        for mark in marks:
            piece = _piece_of(pieces, mark.letter)
            if len(own) >= len(pieces):
                anchor = own[piece]
            elif own and piece == len(pieces) - 1:
                anchor = own[-1]
            else:
                continue
            left = sorted(
                (blob for blob in on_line if blob is not anchor and blob["x"] + blob["w"] <= anchor["x"] + 2),
                key=lambda blob: -(blob["x"] + blob["w"]),
            )
            candidate = left[0] if left else None
            if candidate is None or (
                candidate["area"] > SMALL_LETTER_AREA * typical
                or anchor["x"] - (candidate["x"] + candidate["w"]) > bottom - top + 1
            ):
                candidate = anchor if _taken_for_a_piece(anchor, own, pieces, piece, on_line, typical, ident) else None
            if candidate is None:
                continue
            if is_role_decided(candidate) and candidate["role"] != "mark":
                continue  # a person said it is a letter
            owners = [allocation["word_id"] for allocation in candidate["allocations"]]
            if candidate.get("ownership_explicit") and owners not in ([ident], []):
                continue  # a person gave it to another word
            found[candidate["id"]] = (ident, mark.kind)
    return found


def _taken_for_a_piece(
    anchor: Doc, own: list[Doc], pieces: list[str], piece: int, on_line: list[Doc], typical: float, word_id: int
) -> bool:
    """Whether a word's last body is its small letter, read as the piece whose ink the
    word before took — see :func:`_small_letters`."""
    if piece != len(pieces) - 1 or anchor is not own[-1] or len(own) > len(pieces):
        return False
    if anchor not in on_line or anchor["area"] > SMALL_LETTER_AREA * typical:
        return False
    right = [
        blob
        for blob in on_line
        if blob is not anchor and blob["role"] == "body" and blob["x"] >= anchor["x"] + anchor["w"] - 2
    ]
    if not right:
        return False
    neighbour = min(right, key=lambda blob: blob["x"])
    return word_id not in {allocation["word_id"] for allocation in neighbour["allocations"]}


def _piece_of(pieces: list[str], letter: int) -> int:
    """The index of the piece holding a word's ``letter``-th letter."""
    seen = 0
    for index, piece in enumerate(pieces):
        seen += len(piece)
        if letter < seen:
            return index
    return max(len(pieces) - 1, 0)


def _finish_text_lock(blob: Doc, word_id: int | None) -> None:
    """A blob the text locked, as the reading kept it: the text's mark, of its word.

    Its type is the text's too — the small waw or ya it is — unless a person typed it;
    and the engine's doubts about its role are answered. ``word_id`` is None when the reading
    placed the word on another line: then the ink keeps the owner the reading gave it.
    """
    if blob["role"] != "mark":
        return
    if not is_role_decided(blob):
        blob["decision_source"] = "text"
        blob["attention"] = [flag for flag in blob.get("attention", []) if flag not in ENGINE_DOUBTS]
    if word_id is not None and not blob.get("ownership_explicit"):
        blob["allocations"] = [{"word_id": word_id, "paws": 0}]
    if not is_mark_named_by_person(blob):
        write_reading(blob, ContentsKey((), (blob.get("text_type") or "smallLetter",)))


def _in_reading_order(words: list[Doc]) -> list[Doc]:
    """Words by their place in the text — the text's own order is the reading order."""
    return sorted(words, key=lambda word: word["word_id"])


def find_reasons_to_look(
    blob: Doc, component: InkComponent | None, cut: set[int], conflicts: set[int], released: set[int]
) -> list[str]:
    """Why this blob deserves a look. Signals, never verdicts.

    Recomputed from scratch on every alignment, so a flag disappears once its cause
    has gone. An unflagged blob is not thereby correct — a wrong reading can have an
    exact count and a confident score — which is why confirmation is of the page.

    Three of them are the engine's doubts about itself: a score in the contested band,
    a first guess the count overruled, a tie between readings. Those are *answered*,
    and not raised, when the confirmed examples agree with the role the blob ended up
    with, or the text named it (``decision_source`` "text"). A thin alef scores in the
    contested band on every page; once the examples say body, asking again is noise.
    The examples' role proposals were right 4,569 times out of 4,569 on the first
    mushaf's pages 3 to 10 — they abstain rather than guess.
    """
    flags = []
    if blob["role"] in TEXT_ROLES and not (is_role_decided(blob) or blob.get("ownership_explicit")):
        answered = blob.get("proposed_role") == blob["role"] or blob.get("decision_source") == "text"
        if blob["body_score"] in UNCERTAIN_SCORES and not answered:
            flags.append("uncertain")
        if blob["role"] != blob["initial_role"] and not answered:
            flags.append("search-override")
        if blob.get("proposed_role") and blob["proposed_role"] != blob["role"]:
            flags.append("calibration-disagreement")
        if component is not None and component.ambiguous and not answered:
            flags.append("ambiguous")
    if blob["id"] in cut:
        flags.append("span-boundary")
    if blob["id"] in conflicts:
        flags.append("constraint-conflict")
    if blob["id"] in released and not is_role_decided(blob):
        flags.append("released-lock")
    return flags


# ---------------------------------------------------------------------------
# Edits, preview, save, confirm
# ---------------------------------------------------------------------------
def _blob_ayas(blob: Doc, row: Doc, references: dict[int, Doc]) -> set[str]:
    owned = {references[a["word_id"]]["aya"] for a in blob["allocations"] if a["word_id"] in references}
    if owned:
        return owned
    # Unattached ink can affect any word whose horizontal extent it intersects.
    nearby = {w["aya"] for w in row["words"] if w["end_x"] <= blob["x"] + blob["w"] and w["start_x"] >= blob["x"]}
    return nearby or {word["aya"] for word in row["words"]}


def apply_edits_to_draft(mushaf: Mushaf, review: CalibrationReview, data: Doc) -> Doc:
    """The draft with the client's edits applied — validated, never trusted.

    The client sends every editable line whole: every blob's decisions, a shared
    body's cut among them. Unknown blobs, words outside the span, an ornament's ring
    given a text role, marks carrying PAWs, a cut that doesn't give each of its words
    one piece — all refused as one invalid edit. A symbol, or an ornament's piece other
    than its ring, may be given a text role and back
    (:mod:`api.services.calibration_structure`). Words are not sent: each box is
    taken again from the ink its word now has, and an aya is read again only when
    its ink changed.
    """
    if data["revision"] != review.revision:
        refuse_request("stale_revision")
    document: Doc = copy.deepcopy(review.payload)
    if not is_document_current(document) or not are_line_snapshots_current(mushaf, document.get("lines", [])):
        refuse_request("stale_source")
    incoming = {line["snapshot_id"]: line for line in data["lines"]}
    if len(incoming) != len(data["lines"]) or set(incoming) != {row["snapshot_id"] for row in document["lines"]}:
        refuse_request("invalid_edits", 422)
    references = {word["id"]: word for word in document["stream"]}
    pending = set(document.get("pending_ayas", []))
    for row in document["lines"]:
        edit = incoming[row["snapshot_id"]]
        blobs = {blob["id"]: blob for blob in edit["blobs"]}
        if len(blobs) != len(edit["blobs"]) or set(blobs) != {blob["id"] for blob in row["blobs"]}:
            refuse_request("invalid_edits", 422)
        raster = LineRaster(row["snapshot_id"])
        for blob in row["blobs"]:
            before = copy.deepcopy(blob)
            merge_blob_edit(blob, blobs[blob["id"]], references)
            # A cut decides only which pixels are whose — no aya needs reading again.
            try:
                set_cut_from_edit(blob, blobs[blob["id"]].get("cut"), row["bbox"], raster)
            except CutRefused:
                refuse_request("invalid_edits", 422)
            if any(
                before.get(key) != blob.get(key) for key in ("decided", "allocations", "ownership_explicit", "erased")
            ):
                pending.update(_blob_ayas(before, row, references) | _blob_ayas(blob, row, references))
        _box_words(row)
    document["pending_ayas"] = sorted(pending)
    return document


def merge_blob_edit(blob: Doc, new: Doc, references: dict[int, Doc]) -> None:
    """One blob's edit onto the draft — validated, never trusted. In place.

    What a person decided arrives as the parts of a contents key (``decided``); the
    blob's role follows from it (``blob_contents``). A structure blob may be called text
    and back; an ornament's ring never. Only text ink is erased or given to words, a
    mark carries no pieces, and letters must be pieces of the words the blob goes to.
    """
    allocations = new.get("allocations") or []
    word_ids = [allocation["word_id"] for allocation in allocations]
    if len(set(word_ids)) != len(word_ids) or any(word_id not in references for word_id in word_ids):
        refuse_request("invalid_edits", 422)
    try:
        decided = read_decided_edit(new, blob, references, allocations)
    except ContentsKeyError:
        refuse_request("invalid_edits", 422)
    said = find_role_of_key(decided)
    if said is not None and said not in find_roles_allowed_for_blob(blob):
        refuse_request("invalid_edits", 422)
    role = said or (blob["initial_role"] if blob["initial_role"] not in TEXT_ROLES else blob["role"])
    # Only text ink is erased or given to words: an ornament or a symbol is the
    # page's structure. Structure a person calls text is text, and may be both.
    structural = role not in TEXT_ROLES
    erased = bool(new.get("erased"))
    if erased and structural:
        refuse_request("invalid_edits", 422)
    if structural and allocations:
        refuse_request("invalid_edits", 422)
    if new.get("flag", "") not in FLAGS:
        refuse_request("invalid_edits", 422)
    if len(word_ids) > 1 and not _joinable(word_ids, references, role):
        refuse_request("invalid_edits", 422)
    for allocation in allocations:
        paws_given = allocation["paws"]
        if not isinstance(paws_given, int) or isinstance(paws_given, bool) or not 0 <= paws_given <= MAX_PAWS:
            refuse_request("invalid_edits", 422)
        if role != "body" and paws_given:
            refuse_request("invalid_edits", 422)
    kept = [{"word_id": a["word_id"], "paws": a["paws"]} for a in allocations]
    count = find_decided_paws({"decided": new.get("decided")})
    if new.get("flag") == "broken" and role == "body":
        # A broken piece of a letter: part of a piece its word has already, so none of
        # its own — whatever letters say which piece it belongs to.
        kept = [{**allocation, "paws": 0} for allocation in kept]
    elif count and len(kept) == 1:
        # One word's letters, spelled: they are its pieces.
        kept[0]["paws"] = count
    # Ownership is what the client says is decided. Omitted, it is decided once the
    # owners differ from the stored ones — undoing an accepted preview sends back the
    # reading from before it, and must not turn every owner it changed into a lock.
    ownership = new.get("ownership_explicit")
    if ownership is None:
        ownership = bool(blob.get("ownership_explicit")) or kept != blob["allocations"]
    blob.update(ownership_explicit=bool(ownership) and not structural, flag=new.get("flag", ""), allocations=kept)
    write_decided(blob, decided)
    if said is not None:
        blob["decision_source"] = "human"
    elif blob.get("decision_source") == "human":
        # Released: nobody has decided it now, and the next reading says who does.
        blob["decision_source"] = "search"
    if erased:
        erase_draft_blob(blob)
    elif blob.get("erased"):
        # Restored: ink of the text again, which the next reading places. The key
        # stays, false, so the export can tell a PNG cut before the restore.
        blob["erased"] = False


def _joinable(word_ids: list[int], references: dict[int, Doc], role: str) -> bool:
    """Whether one blob may be shared by these words: a body, over consecutive words
    of one aya — the only words a single piece of ink can join."""
    if role != "body":
        return False
    order = {ident: index for index, ident in enumerate(references)}
    places = sorted(order[ident] for ident in word_ids)
    return places == list(range(places[0], places[0] + len(places))) and (
        len({references[ident]["aya"] for ident in word_ids}) == 1
    )


def refuse_if_context_lines_changed(mushaf: Mushaf, document: Doc) -> None:
    """Refuse to read a page across neighbouring lines that have since changed.

    Reading the page again aligns the ayat that cross its breaks against those
    lines' snapshots; if one of them was re-processed, re-reviewed or erased, the
    reading would place words against ink that is no longer there. Saving and
    confirming read nothing, so only a preview and an accepted one need this.
    """
    if not are_context_lines_current(mushaf, document.get("context", [])):
        refuse_request("stale_context")


def preview(mushaf: Mushaf, page: int, data: Doc) -> Doc:
    """The draft with these edits, re-aligned — shown, never stored.

    Accepting it is the client's business: it sends the previewed state back as an
    ordinary draft save, which is what makes accepting one undoable action and
    discarding it no action at all.
    """
    review = find_review_of_page(mushaf, page)
    if review is None or not review.payload.get("lines"):
        refuse_request("not_processed", 422, page=page)
    edited = apply_edits_to_draft(mushaf, review, data)
    refuse_if_context_lines_changed(mushaf, edited)
    document = align_document(
        mushaf,
        edited,
        affected_ayas=set(edited.get("pending_ayas", [])),
        calibration_locks=True,
    )
    read_words_of_draft(mushaf, document)
    document["pending_ayas"] = []
    document.pop("request", None)
    document.update(
        page=page,
        revision=review.revision,
        confirmed_revision=review.confirmed_revision,
        processed=True,
        stale=False,
        preview=True,
    )
    _attach_urls(mushaf, document)
    return document


def exceptions(document: Doc) -> list[Doc]:
    """What a confirmation must acknowledge: counts that do not close, flagged ink,
    and lines the last alignment could not settle."""
    found: list[Doc] = []
    for row in document.get("lines", []):
        assigned: dict[int, int] = {}
        for blob in row["blobs"]:
            if blob.get("erased"):
                continue
            if blob.get("flag"):
                found.append(
                    {
                        "kind": "flagged",
                        "line_number": row["line_number"],
                        "blob": blob["id"],
                        "detail": blob["flag"],
                    }
                )
            if blob["role"] == "body":
                for allocation in blob.get("allocations", []):
                    assigned[allocation["word_id"]] = assigned.get(allocation["word_id"], 0) + allocation["paws"]
        for word in row["words"]:
            got = assigned.get(word["word_id"], 0)
            if got != word["expected_paws"]:
                found.append(
                    {
                        "kind": "paw-count",
                        "line_number": row["line_number"],
                        "word_id": word["word_id"],
                        "detail": f"{word['text']}: {got}/{word['expected_paws']}",
                    }
                )
        if row.get("status") in ("partial", "unresolved"):
            found.append({"kind": "unresolved", "line_number": row["line_number"], "detail": row.get("reason") or ""})
    return found


# ---------------------------------------------------------------------------
# What every blob holds: the word reader
# ---------------------------------------------------------------------------
def read_words_of_draft(mushaf: Mushaf, document: Doc) -> None:
    """Every word of the document's own lines read by the word reader — what each blob
    holds, each word's gap and check (:mod:`api.services.page_reader`). In place."""
    read_words_of_document(mushaf, document, follows_text=does_mushaf_follow_the_text(mushaf))


# ---------------------------------------------------------------------------
# Erased ink, for the export
# ---------------------------------------------------------------------------
#: Pixels an erased blob's cut reaches past its own into the background around it. Its
#: anti-aliased fringe is fainter than the ink threshold, so the blob's own pixels alone
#: would leave a ghost of it in the PNG. Never into another blob.
ERASE_FRINGE = 1


def erased_ink(mushaf: Mushaf, page: int, lines: list[Line]) -> dict[str, tuple[np.ndarray, int, int]]:
    """The ink a person erased on a page, to cut out of its line PNGs: line id → a mask
    of it (:func:`erased_mask`), and the page x and y of the mask's top-left corner.

    From the page's draft as it stands — what the v2 export writes too. Only for a line
    whose snapshot still describes it: an erase names blobs of the pixels it was made
    on, and a line measured again has other pixels and other ids.
    """
    review = find_review_of_page(mushaf, page)
    rows = {row["line_id"]: row for row in (review.payload.get("lines") or [])} if review else {}
    erasing = {
        key: (line, ids)
        for line in lines
        if (key := str(line.pk)) in rows and (ids := {blob["id"] for blob in rows[key]["blobs"] if blob.get("erased")})
    }
    if not erasing:
        return {}
    stored = {
        str(s.pk): s
        for s in CalibrationSnapshot.objects.filter(mushaf=mushaf, pk__in=[rows[key]["snapshot_id"] for key in erasing])
    }
    found = {}
    for key, (line, ids) in erasing.items():
        snapshot = stored.get(rows[key]["snapshot_id"])
        if snapshot is None or snapshots.source_fingerprint(line) != snapshot.fingerprint:
            continue
        box = snapshot.metadata["bbox"]
        found[key] = (erased_mask(snapshots.read_raster(snapshot), ids), int(box["x"]), int(box["y"]))
    return found


def erased_mask(raster: np.ndarray, erased: set[int]) -> np.ndarray:
    """The pixels of the ``erased`` blobs of a label raster, grown ``ERASE_FRINGE``
    pixels into the background around them — never into another blob."""
    own = np.isin(raster, list(erased))
    height, width = own.shape
    padded = np.pad(own, ERASE_FRINGE)
    grown = own.copy()
    for dy in range(2 * ERASE_FRINGE + 1):
        for dx in range(2 * ERASE_FRINGE + 1):
            grown |= padded[dy : dy + height, dx : dx + width]
    return grown & ((raster == 0) | own)


# ---------------------------------------------------------------------------
# The evaluation gate
# ---------------------------------------------------------------------------
def evaluation_page(mushaf: Mushaf, page: int) -> Doc:
    """Render-ready historical readings; never use the current draft as truth."""
    review = find_review_of_page(mushaf, page)
    confirmed = find_confirmed_revision_of_review(review) if review is not None else None
    processed = (
        CalibrationRevision.objects.filter(
            review=review,
            number=confirmed.payload.get("processed_revision"),
            kind=CalibrationRevisionKind.PROCESSED,
        ).first()
        if confirmed is not None
        else None
    )
    if processed is None or confirmed is None:
        refuse_request("not_found", 404, page=page)
    canonical = processed.payload
    readings = {
        "frozen": canonical.get("frozen", {}),
        "canonical": canonical,
        "calibrated": read_with_own_proposals(mushaf, canonical),
        "confirmed": confirmed.payload,
    }
    reference = copy.deepcopy(confirmed.payload)
    _attach_urls(mushaf, reference)
    lines = []
    for row in reference.get("lines", []):
        variants = {}
        for name, document in readings.items():
            match = next(
                (
                    candidate
                    for candidate in document.get("lines", [])
                    if candidate.get("page_number", page) == page and candidate["line_number"] == row["line_number"]
                ),
                None,
            )
            variants[name] = {
                "words": match["words"] if match else [],
                "unavailable": bool(document.get("error")),
            }
        lines.append(
            {
                "line_number": row["line_number"],
                "bbox": row["bbox"],
                "image_url": row.get("image_url"),
                "readings": variants,
            }
        )
    return {
        "page": page,
        "confirmed_revision": confirmed.number,
        "processed_revision": processed.number,
        "library": read_library_record(canonical),
        "lines": lines,
    }


def evaluation(mushaf: Mushaf) -> Doc:
    """How each confirmed page's automatic results compare with what was confirmed.

    Three results per page, all measured against the confirmation:

    * **frozen** — the engine as frozen, on its cropped-line path (word edges only);
    * **canonical** — full-line measurement, no locks: what the reviewer was shown;
    * **calibrated** — the same with calibration's proposals applied as locks.

    Every proposal was made from confirmed pages *before* its own, so a later page is
    a test the earlier ones never saw. Lock errors are counted separately for body
    and mark. Nothing here switches anything on: the gate is a person reading this.
    """
    pages = []
    for review in CalibrationReview.objects.filter(mushaf=mushaf, confirmed_revision__isnull=False).order_by(
        "page_number"
    ):
        confirmed = find_confirmed_revision_of_review(review)
        if confirmed is None:
            continue
        processed = CalibrationRevision.objects.filter(
            review=review,
            number=confirmed.payload.get("processed_revision"),
            kind=CalibrationRevisionKind.PROCESSED,
        ).first()
        if processed is None:
            continue
        pages.append(evaluate_processed_page(mushaf, review.page_number, processed.payload, confirmed.payload))
    totals: Doc = {}
    for entry in pages:
        for name, counts in entry["results"].items():
            bucket = totals.setdefault(name, {})
            for key, value in counts.items():
                bucket[key] = bucket.get(key, 0) + value
    return {
        "mode": "shadow",
        "activation_allowed": False,
        "gate": "user-review-required",
        "confirmed_pages": len(pages),
        "totals": totals,
        "pages": pages,
    }


def evaluate_processed_page(mushaf: Mushaf, page: int, processed: Doc, confirmed: Doc) -> Doc:
    truth = {
        (row["snapshot_id"], blob["id"]): blob["role"]
        for row in confirmed.get("lines", [])
        for blob in row["blobs"]
        if blob["role"] in TEXT_ROLES and not blob.get("erased")
    }
    truth_words = _placements(confirmed.get("lines", []), page)
    canonical = processed
    calibrated = read_with_own_proposals(mushaf, processed)
    frozen = _placements(processed.get("frozen", {}).get("lines", []), page)
    results = {
        "frozen": _word_errors(frozen, truth_words, page),
        "canonical": {
            **count_role_errors(canonical, truth),
            **_word_errors(_placements_of(canonical, page), truth_words, page),
        },
        "calibrated": {
            **count_role_errors(calibrated, truth),
            **_word_errors(_placements_of(calibrated, page), truth_words, page),
        },
    }
    proposals = {"body": {"made": 0, "wrong": 0}, "mark": {"made": 0, "wrong": 0}}
    for row in processed.get("lines", []):
        for blob in row["blobs"]:
            proposed = blob.get("proposed_role")
            key = (row["snapshot_id"], blob["id"])
            if proposed in proposals and key in truth:
                proposals[proposed]["made"] += 1
                proposals[proposed]["wrong"] += truth[key] != proposed
    released = sum("released-lock" in blob["attention"] for row in calibrated.get("lines", []) for blob in row["blobs"])
    return {
        "page": page,
        "library": read_library_record(processed),
        "blobs": len(truth),
        "words": len(truth_words),
        "proposals": proposals,
        "released_locks": released,
        "results": results,
    }


def read_with_own_proposals(mushaf: Mushaf, processed: Doc) -> Doc:
    """The processed page re-read with its own proposals applied as locks."""
    document = copy.deepcopy(processed)
    document.pop("shown", None)
    document.setdefault("context", [])
    for row in document["lines"]:
        row["words"] = []
        for blob in row["blobs"]:
            blob.update(explicit=False, ownership_explicit=False, allocations=[], role=blob["initial_role"])
    try:
        return align_document(mushaf, document, calibration_locks=True)
    except Exception:  # a missing snapshot must not sink the whole report
        logger.exception("Calibrated re-read failed for page %s", processed.get("page"))
        return {"lines": [], "error": True}


#: Where a word was placed: its line (page, line number) and both edges.
Placement = tuple[tuple[int, int], int, int]


def _placements(rows: list[Doc], page: int) -> dict[int, list[Placement]]:
    """Every labelled word's placements, each with the line it is on.

    The line matters: a word placed on the wrong line at the right x is still wrong,
    and a word placed twice has been placed twice.
    """
    found: dict[int, list[Placement]] = {}
    for row in rows:
        line = (int(row.get("page_number", page)), int(row["line_number"]))
        for word in row["words"]:
            if word["word_id"]:
                found.setdefault(word["word_id"], []).append((line, word["start_x"], word["end_x"]))
    return found


def _placements_of(document: Doc, page: int) -> dict[int, list[Placement]]:
    """A reading's placements on the page *and* its context lines: a word of this
    page that the reading put on the neighbouring page is on the wrong line, which
    is a different mistake from not placing it."""
    return _placements(document.get("lines", []) + document.get("context", []), page)


def count_role_errors(document: Doc, truth: dict[tuple[str, int], str]) -> Doc:
    wrong = {"body_as_mark": 0, "mark_as_body": 0}
    for row in document.get("lines", []):
        for blob in row["blobs"]:
            expected = truth.get((row["snapshot_id"], blob["id"]))
            # Body read as mark, or mark as body: a symbol a person called text is
            # neither, and counts in no column.
            if expected is None or blob["role"] == expected or blob["role"] not in TEXT_ROLES:
                continue
            wrong["body_as_mark" if expected == "body" else "mark_as_body"] += 1
    return wrong


def _word_errors(found: dict[int, list[Placement]], truth: dict[int, list[Placement]], page: int) -> Doc:
    """How one reading's words differ from the confirmed ones, one count per way.

    * **moved** — on the right line, with an edge off by more than ``EDGE_TOLERANCE``;
    * **wrong line** — placed, but on another line than the confirmation's;
    * **missing** — not placed at all;
    * **duplicated** — placed more than once;
    * **extra** — placed on this page, though the confirmation has no such word here.
    """
    counts = {"words_moved": 0, "words_wrong_line": 0, "words_missing": 0, "words_duplicated": 0, "words_extra": 0}
    for word_id, confirmed in truth.items():
        line, start, end = confirmed[0]
        places = found.get(word_id, [])
        if not places:
            counts["words_missing"] += 1
            continue
        if len(places) > 1:
            counts["words_duplicated"] += 1
        same = [place for place in places if place[0] == line]
        if not same:
            counts["words_wrong_line"] += 1
        elif abs(same[0][1] - start) > EDGE_TOLERANCE or abs(same[0][2] - end) > EDGE_TOLERANCE:
            counts["words_moved"] += 1
    counts["words_extra"] = sum(
        1 for word_id, places in found.items() if word_id not in truth and any(place[0][0] == page for place in places)
    )
    return counts
