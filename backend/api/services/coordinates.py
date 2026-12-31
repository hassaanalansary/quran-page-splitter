"""ORM <-> coordinate mapping for pages, lines, and segments.

Four responsibilities:
  * ``write_coords_to_page`` — engine output dict -> rows (structure only)
  * ``page_to_dict``         — rows -> editor dict (flat bbox fields, DB type values)
  * ``renumber_from``        — recompute sura/aya forward from one edited page
  * ``renumber_mushaf``      — the same walk over a whole mushaf, validated first

**The walk is the only writer of ``Line.sura`` and ``Segment.aya_number``.** Those
two columns are a cache of a derivation, not measurements, and detection must not
write them: a processing run sees only its own page range and numbers it from its
own seed, so two runs over different ranges disagree and the mushaf ends up holding
one range's numbering spliced into another's. Detection writes structure — line
boxes, types, cuts, ``has_separator`` — and the walk turns that into numbers once.
"""

from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Prefetch, QuerySet

from api.models import Line, LineTypeChoices, Mushaf, Page, ProcessingRun, Segment
from api.services.media_urls import build_versioned_media_url
from quran.models import SuraAyaCount

# Engine line-type string -> DB LineTypeChoices value.
_ENGINE_TO_DB_TYPE = {
    "sura_header": LineTypeChoices.SURA_HEADER,
    "besmella": LineTypeChoices.BESMELLA,
    "text": LineTypeChoices.TEXT,
}


# ---------------------------------------------------------------------------
# Write: engine coordinate dict -> rows
# ---------------------------------------------------------------------------
def write_coords_to_page(*, mushaf: Mushaf, page_number: int, run: ProcessingRun, coord_page: dict) -> Page:
    """Persist one engine coordinate page into Page + Line + Segment rows.

    Replaces any existing rows for that logical page (reprocessing overwrites it).

    Writes *structure only*: ``Line.sura`` and ``Segment.aya_number`` are deliberately
    left null. Detection finds where the lines and the separators are; it does not get
    to decide the numbering, because it only ever sees the page range of its own run and
    numbers that range from that run's own seed. Two runs over different ranges then
    disagree, which is how a third of one mushaf's segments ended up contradicting the
    rest of it. ``renumber_mushaf`` fills both columns from a single forward walk once the
    run finishes. Until it does they stay null — visibly missing rather than quietly
    wrong, which is the whole point of not writing a guess here.

    All the page's lines go in one INSERT and all its segments in another. A container
    reaches the database through a tunnel, where every statement costs about 28 ms.
    """
    crop = coord_page.get("crop_box")
    # Machine output is unreviewed; (re)processing clears any prior review flag, and
    # the finalized one with it: the lines it was given for are rebuilt below.
    defaults: dict = {
        "last_run": run,
        "reviewed": False,
        "lines_finalized": False,
        "line_padding": None,
        "sura_header_padding": None,
    }
    if crop:
        defaults |= {
            "bbox_x": crop["x"],
            "bbox_y": crop["y"],
            "bbox_w": crop["w"],
            "bbox_h": crop["h"],
        }
    page, _ = Page.objects.update_or_create(mushaf=mushaf, page_number=page_number, defaults=defaults)
    page.lines.all().delete()

    lines: list[Line] = []
    segments: list[Segment] = []
    for line_data in coord_page.get("lines", []):
        bbox = line_data["line_bbox"]
        line = Line(
            page=page,
            line_number=line_data["line_number"],
            type=_ENGINE_TO_DB_TYPE[line_data["type"]],
            sura_id=None,
            bbox_x=bbox["x"],
            bbox_y=bbox["y"],
            bbox_w=bbox["w"],
            bbox_h=bbox["h"],
            # Detection's box is the band, and the cut until Finalize trims or pads it.
            band_y=bbox["y"],
            band_h=bbox["h"],
        )
        lines.append(line)
        if line_data["type"] == "text":
            segments += [
                Segment(
                    line=line,  # not saved yet, but its id is a UUID that it has already
                    segment_order=index,
                    bbox_x=segment["bbox"]["x"],
                    bbox_w=segment["bbox"]["w"],
                    has_separator=segment["has_separator"],
                    aya_number=None,
                )
                for index, segment in enumerate(line_data.get("segments", []), start=1)
            ]
    Line.objects.bulk_create(lines)
    Segment.objects.bulk_create(segments)
    return page


# ---------------------------------------------------------------------------
# Read: rows -> editor dict (flat bbox fields, DB type values)
# ---------------------------------------------------------------------------
def page_to_dict(page: Page) -> dict:
    """Serialize a page's rows into the editor's coordinate representation."""
    return {
        "page_number": page.page_number,
        "bbox": page_column(page),
        "lines_finalized": page.lines_finalized,
        "line_padding": page.line_padding,
        "sura_header_padding": page.sura_header_padding,
        "lines": [serialize_line(line) for line in find_page_lines_in_order(page)],
    }


def find_page_lines_in_order(page: Page) -> QuerySet[Line]:
    """A page's lines by line number, with their segments and erase strokes."""
    return page.lines.order_by("line_number").prefetch_related(
        Prefetch("segments", queryset=Segment.objects.order_by("segment_order")),
        "erase_strokes",
    )


def _page_bbox(page: Page) -> dict | None:
    if page.bbox_x is None:
        return None
    return {"x": page.bbox_x, "y": page.bbox_y, "w": page.bbox_w, "h": page.bbox_h}


def page_column(page: Page) -> dict | None:
    """The page's text-column bounds, used to crop uniform-width line PNGs.

    Processed pages carry a real crop box. Manually-added pages carry only a 1x1
    placeholder, so the column is DERIVED from the union (bounding box) of their
    line boxes — each line's x/w already tracks its content, so the union is the
    text column. Nothing is stored; it re-derives as the page is edited.
    """
    if page.bbox_x is not None and page.bbox_w is not None and page.bbox_w > 1:
        return {"x": page.bbox_x, "y": page.bbox_y, "w": page.bbox_w, "h": page.bbox_h}
    lines = list(page.lines.all())
    if not lines:
        return _page_bbox(page)
    left = min(line.bbox_x for line in lines)
    top = min(line.bbox_y for line in lines)
    right = max(line.bbox_x + line.bbox_w for line in lines)
    bottom = max(line.bbox_y + line.bbox_h for line in lines)
    return {"x": left, "y": top, "w": right - left, "h": bottom - top}


def find_line_band(line: Line) -> tuple[int, int]:
    """A line's band as ``(y, h)``: its box as detection found it and Review corrected
    it, valley to valley. Aya and word heights on the page come from here, never from
    the cut Finalize trims and pads (``bbox_y``/``bbox_h``), which reaches into the
    neighbouring lines. A row that never recorded a band has its cut for one."""
    if line.band_y is None or line.band_h is None:
        return line.bbox_y, line.bbox_h
    return line.band_y, line.band_h


def find_padding_of_line(line_type: str, line_padding: int | None, sura_header_padding: int | None) -> int | None:
    """The padding Finalize gave a line of this type, as its page recorded it. The
    page-wide padding grows every line, headers too, until the headers' own is known."""
    if line_type == LineTypeChoices.SURA_HEADER and sura_header_padding is not None:
        return sura_header_padding
    return line_padding


def find_band_from_padding(bbox_y: int, bbox_h: int, padding: int | None) -> tuple[int, int]:
    """The band under a cut padded by ``padding`` above and below, for rows that never
    recorded one (a bundle from before bands). The cut itself when there is no padding
    to take off, or taking it off would leave no line; a hand trim stays in."""
    if not padding:
        return bbox_y, bbox_h
    band_h = bbox_h - 2 * padding
    if band_h < 1:
        return bbox_y, bbox_h
    return max(0, bbox_y + padding), band_h


def serialize_line(line: Line) -> dict:
    """One line, its segments and its erase strokes, as the editor reads them."""
    return {
        "id": str(line.id),
        "line_number": line.line_number,
        "type": line.type,
        "sura_number": line.sura_id,
        "bbox_x": line.bbox_x,
        "bbox_y": line.bbox_y,
        "bbox_w": line.bbox_w,
        "bbox_h": line.bbox_h,
        "segments": [
            {
                "id": str(segment.id),
                "segment_order": segment.segment_order,
                "bbox_x": segment.bbox_x,
                "bbox_w": segment.bbox_w,
                "has_separator": segment.has_separator,
                "aya_number": segment.aya_number,
                "sura_number": line.sura_id,
            }
            for segment in line.segments.all()
        ],
        "erase_strokes": [
            {"brush_size": stroke.brush_size, "points": stroke.points} for stroke in line.erase_strokes.all()
        ],
        "erase_edge_ink": line.erase_edge_ink,
        # A re-export saves over the same file, so the URL carries the row's
        # version (the export saves the row) and the browser fetches the new cut.
        "line_png": build_versioned_media_url(line.line_png.name, line.updated_at),
    }


# ---------------------------------------------------------------------------
# Renumber: recompute sura/aya forward across consecutive pages
# ---------------------------------------------------------------------------
def renumber_from(page: Page) -> None:
    """Recompute sura/aya from ``page`` forward through consecutive pages.

    Seeded from the previous page's exit state (or the run's start for the first
    page). Stops at a page-number gap or once a page yields no change (the shift
    has converged, so everything downstream is already correct).
    """
    sura, aya = entry_state(page)
    current: Page | None = page
    while current is not None:
        changed, (sura, aya) = _renumber_page(current, sura, aya)
        if not changed:
            break
        current = _consecutive(current, 1)


def entry_state(page: Page) -> tuple[int, int]:
    previous = _consecutive(page, -1)
    if previous is not None:
        return _exit_state(previous)
    run = page.last_run
    if run is not None and isinstance(run.settings, dict):
        return (
            int(run.settings.get("start_sura", 1)),
            int(run.settings.get("start_aya", 1)),
        )
    return 1, 1


def _exit_state(page: Page) -> tuple[int, int]:
    last_line = page.lines.order_by("-line_number").first()
    if last_line is None:
        return 1, 1
    sura = last_line.sura_id or 1
    if last_line.type != LineTypeChoices.TEXT:
        return sura, 1
    last_seg = last_line.segments.order_by("-segment_order").first()
    if last_seg is None or last_seg.aya_number is None:
        return sura, 1
    return sura, last_seg.aya_number + (1 if last_seg.has_separator else 0)


def _renumber_page(page: Page, sura: int, aya: int) -> tuple[bool, tuple[int, int]]:
    line_updates: list[Line] = []
    seg_updates: list[Segment] = []
    for line in find_page_lines_in_order(page):
        if line.type == LineTypeChoices.SURA_HEADER and aya != 1:
            sura += 1
            aya = 1
        if line.sura_id != sura:
            line.sura_id = sura
            line_updates.append(line)
        if line.type == LineTypeChoices.TEXT:
            for segment in line.segments.all():
                if segment.aya_number != aya:
                    segment.aya_number = aya
                    seg_updates.append(segment)
                if segment.has_separator:
                    aya += 1
    if line_updates:
        Line.objects.bulk_update(line_updates, ["sura"])
    if seg_updates:
        Segment.objects.bulk_update(seg_updates, ["aya_number"])
    return bool(line_updates or seg_updates), (sura, aya)


def _consecutive(page: Page, delta: int) -> Page | None:
    return Page.objects.filter(mushaf_id=page.mushaf_id, page_number=page.page_number + delta).first()


# ---------------------------------------------------------------------------
# Renumber a whole mushaf, and say where it does not add up
# ---------------------------------------------------------------------------
@dataclass
class RenumberPlan:
    """What one forward walk over a mushaf would write, and whether it adds up."""

    pages: int
    #: The rows whose number is wrong or missing. They carry the right one already, but are
    #: not saved: ``renumber_mushaf`` does that.
    changed_lines: list[Line]
    changed_segments: list[Segment]
    exit_state: tuple[int, int]
    #: Suras whose separator count disagrees with the counting system — each one
    #: a page where a separator was missed or invented. Reported, not fatal: see
    #: :func:`renumber_mushaf` for why the numbering is still written.
    problems: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.problems

    @property
    def changes(self) -> int:
        return len(self.changed_lines) + len(self.changed_segments)


def plan_renumber(mushaf: Mushaf) -> RenumberPlan:
    """Walk the mushaf without writing, and check the result against the qiraa.

    The walk is the same one ``_renumber_page`` performs — seed from the first
    page's entry state, a sura header starts the next sura, every ``has_separator``
    segment closes an aya. Here it collects the rows that *would* change, with their
    new number set but not saved, and then asks an independent question: does each
    sura's ornament count match the number of ayat that sura has in this mushaf's
    counting system?

    That check comes from a source with no connection to this pipeline — the
    ``quran`` app's seeded ``SuraAyaCount`` — so agreement is evidence rather than
    a restatement. A mismatch means a separator was missed or invented on some
    page, which shifts every aya after it in that sura: worth reporting loudly,
    and worth fixing in review rather than in this column.

    Only **fully covered** suras are checked. A run over 50 pages sees a slice of a
    sura and can never match its full count; flagging those would be noise.
    """
    counting_system = mushaf.rawi.counting_system if mushaf.rawi else None
    expected: dict[int, int] = {}
    if counting_system is not None:
        expected = dict(SuraAyaCount.objects.filter(counting_system=counting_system).values_list("sura_id", "count"))

    pages = list(
        Page.objects.filter(mushaf=mushaf)
        .order_by("page_number")
        .prefetch_related(Prefetch("lines", queryset=Line.objects.order_by("line_number").prefetch_related("segments")))
    )
    if not pages:
        return RenumberPlan(pages=0, changed_lines=[], changed_segments=[], exit_state=(1, 1))

    changed_lines: list[Line] = []
    changed_segments: list[Segment] = []
    ornaments: dict[int, int] = {}
    checkable: set[int] = set()
    sura = aya = 1

    for group in split_pages_at_gaps(pages):
        # Each run of consecutive pages is walked on its own. Carrying the cursor
        # across a page-number gap would be inventing numbering for pages that are
        # not there — two of these mushafs hold 50-odd pages scattered over the
        # whole book.
        sura, aya = entry_state(group[0])
        entered_at: dict[int, int] = {sura: aya}
        for page in group:
            for line in page.lines.all():
                if line.type == LineTypeChoices.SURA_HEADER and aya != 1:
                    # The sura just left was seen end to end only if this walk also
                    # saw it begin; otherwise its separator count means nothing.
                    if entered_at.get(sura) == 1:
                        checkable.add(sura)
                    sura += 1
                    aya = 1
                    entered_at.setdefault(sura, 1)
                if line.sura_id != sura:
                    line.sura_id = sura
                    changed_lines.append(line)
                if line.type != LineTypeChoices.TEXT:
                    continue
                for segment in sorted(line.segments.all(), key=lambda s: s.segment_order):
                    if segment.aya_number != aya:
                        segment.aya_number = aya
                        changed_segments.append(segment)
                    if segment.has_separator:
                        ornaments[sura] = ornaments.get(sura, 0) + 1
                        aya += 1
        # The sura the group ends inside is never complete — the next page is missing.

    system_name = counting_system.name if counting_system else "?"
    problems = [
        f"sura {number}: the walk counted {ornaments.get(number, 0)} separators, "
        f"{system_name} has {expected[number]} ayat"
        for number in sorted(checkable)
        if number in expected and ornaments.get(number, 0) != expected[number]
    ]
    return RenumberPlan(
        pages=len(pages),
        changed_lines=changed_lines,
        changed_segments=changed_segments,
        exit_state=(sura, aya),
        problems=problems,
    )


def split_pages_at_gaps(pages: list[Page]) -> list[list[Page]]:
    """Split page-number-ordered pages into runs with no gaps."""
    groups: list[list[Page]] = [[pages[0]]]
    for page in pages[1:]:
        if page.page_number == groups[-1][-1].page_number + 1:
            groups[-1].append(page)
        else:
            groups.append([page])
    return groups


def renumber_mushaf(mushaf: Mushaf, *, dry_run: bool = False) -> RenumberPlan:
    """Rewrite every ``Line.sura`` and ``Segment.aya_number`` from one forward walk.

    Unlike ``renumber_from`` this never stops early: it is repairing rows that a
    second writer left behind, so a page that happens to already agree says nothing
    about the pages after it.

    It writes **even when the validation finds a sura that does not add up**, and
    hands the problems back for the caller to report. That is deliberate: the walk
    is a coherent forward pass over reviewed structure, so it is the best answer
    available, and the alternative to writing it is leaving the columns null —
    which empties the coordinates export, since ``export.coordinates_json`` skips
    segments without an aya. A missed separator makes the numbering *shift*; it
    does not make it worthless. The problems list is a diagnostic pointing at the
    pages that still need a human, not a reason to store nothing.
    """
    plan = plan_renumber(mushaf)
    if not dry_run:
        with transaction.atomic():
            Line.objects.bulk_update(plan.changed_lines, ["sura"], batch_size=500)
            Segment.objects.bulk_update(plan.changed_segments, ["aya_number"], batch_size=500)
    return plan
