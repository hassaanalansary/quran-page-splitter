"""Find a draft's lines and blobs again on a page that changed since, by where they are.

A draft names its lines and blobs by id, and both ids are new once a line's box, strokes
or ayat change. The ink itself does not move: it is the same PDF page, and a draft keeps
every box in page pixels. So what sits in the same place is the same line, or the same
blob::

    find_lines_of_rows      a draft's rows  → the page's lines as they are now
    find_rows_again         a draft's rows  → an earlier draft's, of the same lines
    find_blobs_again        a row's blobs   → the earlier row's, of the same ink
"""

from __future__ import annotations

from typing import Any

from api.models import Line, LineTypeChoices

Doc = dict[str, Any]
#: Where a line sits on its page: its top, and its height.
Place = tuple[int, int]

#: The least two boxes of one blob overlap, of all they cover together. The ink does not
#: move, but each line picks its own ink threshold, so a small dot's box may gain or lose
#: a pixel on a side.
SAME_BLOB_OVERLAP = 0.6


def find_lines_of_rows(rows: list[Doc], lines: list[Line]) -> dict[str, Line]:
    """The line each row was read from, as the page has it now, by the row's snapshot id.

    By the line's own id while it lasts, else the text line in its place. A row whose
    line is gone from the page is left out.
    """
    by_id = {str(line.pk): line for line in lines if line.type == LineTypeChoices.TEXT}
    found = {row["snapshot_id"]: by_id[row["line_id"]] for row in rows if row["line_id"] in by_id}
    taken = {str(line.pk) for line in found.values()}
    for page_number in {row["page_number"] for row in rows}:
        lost = {
            row["snapshot_id"]: place_of_row(row)
            for row in rows
            if row["page_number"] == page_number and row["snapshot_id"] not in found
        }
        free = {
            key: (line.bbox_y, line.bbox_h)
            for key, line in by_id.items()
            if key not in taken and line.page.page_number == page_number
        }
        found.update({snapshot_id: by_id[key] for snapshot_id, key in match_places(lost, free).items()})
    return found


def find_rows_again(rows: list[Doc], earlier: list[Doc]) -> dict[str, Doc]:
    """The earlier draft's row of the same line, by each row's snapshot id: the one of the
    same snapshot, else the one in the same place."""
    by_snapshot = {row["snapshot_id"]: row for row in earlier}
    found = {row["snapshot_id"]: by_snapshot[row["snapshot_id"]] for row in rows if row["snapshot_id"] in by_snapshot}
    changed = {row["snapshot_id"]: place_of_row(row) for row in rows if row["snapshot_id"] not in found}
    left = {key: place_of_row(row) for key, row in by_snapshot.items() if key not in found}
    found.update({now: by_snapshot[was] for now, was in match_places(changed, left).items()})
    return found


def place_of_row(row: Doc) -> Place:
    return row["bbox"]["y"], row["bbox"]["h"]


def match_places(wanted: dict[str, Place], places: dict[str, Place]) -> dict[str, str]:
    """Pair the places that share the most rows of pixels first, one to one. Two places
    are the same line only when they share at least half of the shorter one."""
    shared = sorted(
        (
            (min(top + height, other_top + other_height) - max(top, other_top), key, other)
            for key, (top, height) in wanted.items()
            for other, (other_top, other_height) in places.items()
        ),
        reverse=True,
    )
    found: dict[str, str] = {}
    for rows, key, other in shared:
        if rows <= 0 or key in found or other in found.values():
            continue
        if rows * 2 >= min(wanted[key][1], places[other][1]):
            found[key] = other
    return found


def find_blobs_again(blobs: list[Doc], earlier: list[Doc]) -> dict[int, Doc]:
    """The earlier blob of the same ink, by each blob's id, one to one. A blob that was
    joined to another, or cut in two, is new ink and is left out. When most of the blobs
    are not found, the two are not one line at all (another PDF page now stands there),
    and none is."""
    overlaps = sorted(
        (
            (overlap, blob["id"], was["id"])
            for blob in blobs
            for was in earlier
            if (overlap := measure_overlap(blob, was)) >= SAME_BLOB_OVERLAP
        ),
        reverse=True,
    )
    by_id = {blob["id"]: blob for blob in earlier}
    found: dict[int, Doc] = {}
    taken: set[int] = set()
    for _overlap, ident, was_ident in overlaps:
        if ident not in found and was_ident not in taken:
            found[ident] = by_id[was_ident]
            taken.add(was_ident)
    return found if len(found) * 2 >= min(len(blobs), len(earlier)) else {}


def measure_overlap(one: Doc, other: Doc) -> float:
    """The share of all that two boxes cover which both of them cover."""
    width = min(one["x"] + one["w"], other["x"] + other["w"]) - max(one["x"], other["x"])
    height = min(one["y"] + one["h"], other["y"] + other["h"]) - max(one["y"], other["y"])
    if width <= 0 or height <= 0:
        return 0.0
    both = width * height
    return float(both / (one["w"] * one["h"] + other["w"] * other["h"] - both))


__all__ = ["find_blobs_again", "find_lines_of_rows", "find_rows_again"]
