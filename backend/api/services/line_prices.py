"""What the library says before a line search: pieces printed as one, and pins.

The line search reads blobs against their words' piece counts. Two things the library
knows change its prices, never its rules (``core.word_boundary.alignment``):

* **pins** — a body the library is sure of is pinned to its pieces: read as others, or
  left out, it costs ``PIN_PRICE`` (``Blob.library_key``). Sure means its nearest key is
  within the library's LIMIT (``PIN_SHARE`` of it) and ahead of every other answer by
  ``PIN_MARGIN``: the nearest key of other pieces, and the nearest mark — sure it is a
  letter at all, not only which piece. No word is named and nothing need be unique:
  يد printed twice in an aya is pinned twice, and the search's order chooses which word
  takes which. Pins box a touching pair in, so it can shift the words up to the next
  pin and no further;
* **pieces printed as one** — a blob below the pin bar whose nearest key is two or more
  pieces of one word (إلا's ``إ+لا``) may be read as that many for free, and as one at
  the library's price, as sure as the library is (``Blob.library_paws``).

Only the span's own words are asked about, and only for blobs nobody decided.

Replayed on Shamarly's pages 2 to 10, each page read with only the earlier pages'
library (``wl-out/reader-replay``): bodies in their right word went from 93.0% with the
anchors these replace (distance only, on a piece no other word of the span had) to
98.7%, with their right pieces from 85.8% to 97.2%.
"""

from __future__ import annotations

from typing import Any

from api.models import CalibrationSnapshot
from api.services import calibration_snapshots as snapshots
from core.text import paws
from core.text.contents import ContentsKey
from core.word_boundary.calibration import SURE_CONFIDENCE, SURE_PRICE
from core.word_boundary.library import Library

Doc = dict[str, Any]

#: The longest run of one word's pieces asked about as printed as one.
LONGEST_RUN = 3
#: A pin's shape must lie within this share of the library's LIMIT. The whole LIMIT:
#: replayed on Shamarly's pages 2 to 10, a tighter bar (half of it) left more bodies to
#: the count, and fewer were read right (97.4% in their word against 98.7%).
PIN_SHARE = 1.0
#: And this much nearer than the nearest key of other pieces: the margin is what makes a
#: match trustworthy, not the distance.
PIN_MARGIN = 0.06


def list_span_keys(stream: list[Doc]) -> list[ContentsKey]:
    """Every key the span's words allow: each piece, and each run of up to
    ``LONGEST_RUN`` pieces inside a word."""
    keys: set[ContentsKey] = set()
    for word in stream:
        pieces = tuple(paws(word["text"]))
        for start in range(len(pieces)):
            for end in range(start + 1, min(len(pieces), start + LONGEST_RUN) + 1):
                keys.add(ContentsKey(pieces[start:end], ()))
    return sorted(keys, key=lambda key: key.bodies or ())


def find_pin(
    distances: dict[ContentsKey, float], limit: float, nearest_mark: float | None = None
) -> tuple[str, ...] | None:
    """The pieces a body is pinned to: its nearest key's, when near enough and clearly
    ahead of every other answer — the nearest key of other pieces, and the nearest mark
    of any kind (``nearest_mark``), so the picture is sure the blob is a letter at all;
    None when the library is not that sure."""
    ranked = sorted(distances.items(), key=lambda item: item[1])
    key, nearest = ranked[0]
    if not key.bodies or None in key.bodies or nearest > PIN_SHARE * limit:
        return None
    rivals = [distance for rival, distance in ranked[1:] if rival.bodies != key.bodies]
    if nearest_mark is not None:
        rivals.append(nearest_mark)
    if rivals and min(rivals) - nearest < PIN_MARGIN:
        return None
    return tuple(body for body in key.bodies if body is not None)


def price_blobs_by_library_keys(
    readings: list[tuple[Doc, Any]],
    stored: dict[str, CalibrationSnapshot],
    stream: list[Doc],
    library: Library,
) -> None:
    """Set ``library_key`` and ``library_paws`` on the blobs of ``readings`` (each a draft
    row and its measured ink) — see the module docstring. In place."""
    keys = list_span_keys(stream)
    if not keys or not len(library.refs):
        return
    for row, ink in readings:
        snapshot = stored.get(row["snapshot_id"])
        if snapshot is None:
            continue
        features = snapshots.blob_features(snapshot)
        free = [
            blob
            for blob in ink.components
            if blob.label in features
            and blob.locked_role is None
            and blob.paw_count == 1
            and blob.assigned_word_id is None
        ]
        if not free:
            continue
        measured = [features[blob.label] for blob in free]
        # The nearest mark of each blob, a rival every pin must beat: a hamza is a small
        # ء piece, a small meem a small م.
        nearest_marks = [answer.get("nearest_mark") for answer in library.roles_of(measured)]
        for blob, distances, nearest_mark in zip(
            free, library.compare_with_keys(measured, keys), nearest_marks, strict=True
        ):
            if not distances:
                continue
            pin = find_pin(distances, library.limit, nearest_mark)
            if pin is not None:
                blob.library_key = pin
                continue
            key, nearest = min(distances.items(), key=lambda item: item[1])
            if nearest > library.limit or not key.bodies:
                continue
            bodies = [body for body in key.bodies if body is not None]
            if len(bodies) > 1:
                single = min((d for k, d in distances.items() if k.bodies and len(k.bodies) == 1), default=None)
                confidence = 1.0 if single is None else (single - nearest) / max(single + nearest, 1e-9)
                blob.library_paws = len(bodies)
                blob.library_paws_price = round(SURE_PRICE * min(1.0, confidence / SURE_CONFIDENCE))
