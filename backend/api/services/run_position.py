"""How far a detection run has come.

Each page is stored the moment it is done, so the stored pages say it: how many of the
range are done, and the sura and aya that the next page starts in. For a new run that is
none, and where the run was told to start. When a container is lost on the way, the next
one goes on from there, on the same run and in the same log (``processing.process``).
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Count, Q

from api.models import Line, LineTypeChoices, Page, ProcessingRun
from core.page_detection import QuranTracker


@dataclass(frozen=True)
class RunPosition:
    pages_saved: int
    #: The next page's place in the run's range, counted from 1.
    next_page_index: int
    #: The engine's own cursor, as it stood when the last stored page was done.
    tracker: QuranTracker


def find_position_of_run(run: ProcessingRun) -> RunPosition:
    page_numbers = list(
        Page.objects.filter(last_run=run, page_number__range=(run.page_range_start, run.page_range_end))
        .order_by("page_number")
        .values_list("page_number", flat=True)
    )
    last_page = page_numbers[-1] if page_numbers else run.page_range_start - 1
    return RunPosition(
        pages_saved=len(page_numbers),
        next_page_index=last_page - run.page_range_start + 2,
        tracker=walk_stored_pages(run),
    )


def walk_stored_pages(run: ProcessingRun) -> QuranTracker:
    """The walk of ``core.page_detection.track_positions``, over stored lines. The rows
    themselves are numbered only when the run ends."""
    tracker = QuranTracker(current_sura=run.settings["start_sura"], current_aya=run.settings["start_aya"])
    lines = (
        Line.objects.filter(page__last_run=run)
        .order_by("page__page_number", "line_number")
        .annotate(separators=Count("segments", filter=Q(segments__has_separator=True)))
    )
    for line_type, separators in lines.values_list("type", "separators"):
        if line_type != LineTypeChoices.SURA_HEADER:
            tracker.pending_besmella = False
            tracker.current_aya += separators
        elif tracker.current_aya != 1:
            tracker.advance_sura()
        else:
            tracker.pending_besmella = True
    return tracker
