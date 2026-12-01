"""Roles priced by the fingerprint library, and missing PAWs placed by likely touching
joins. No database."""

from dataclasses import replace
from types import SimpleNamespace
from typing import cast
from unittest import TestCase

from PIL import Image, ImageDraw

from core.word_boundary.alignment import (
    LineParse,
    ParseRecord,
    apply_parse_roles,
    leave_body_out,
    price_off_count,
    price_pin,
)
from core.word_boundary.calibration import (
    COUNT_WEIGHT,
    PIN_PRICE,
    SURE_CONFIDENCE,
    SURE_PRICE,
    UNCLAIMED_LETTER_CONFIDENCE,
)
from core.word_boundary.engine import detect_prepared
from core.word_boundary.ink import Blob, LineInk, analyse_line
from core.word_boundary.inputs import LineImage, WordBoundaryInput, WordInput
from core.word_boundary.separators import split_separators


def line(bodies, marks=(), label="line-01.png"):
    """Letters as 30x20 blocks on the writing line; marks as 8x6 blocks above it."""
    image = Image.new("RGBA", (400, 60), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for x in bodies:
        draw.rectangle([x, 20, x + 29, 40], fill=(0, 0, 0, 255))
    for x in marks:
        draw.rectangle([x, 4, x + 7, 9], fill=(0, 0, 0, 255))
    return LineImage(image, label, f"test:{label}", [], None)


def words(paws, weights=None):
    weights = weights or [COUNT_WEIGHT] * len(paws)
    return [WordInput(f"w{i}", count, 0, 0, "7:82", 100 + i, short_weight=weights[i]) for i, count in enumerate(paws)]


def read(lines, stream, priced=None):
    """The engine's reading, with ``priced`` (label → (role, confidence)) set from a
    library first."""
    source = WordBoundaryInput(lines, stream, ijam="ignore")
    inks = [analyse_line(item) for item in lines]
    for ink in inks:
        split_separators(ink, None)
        for blob in ink.components:
            if priced and blob.label in priced:
                blob.library_role, blob.library_confidence = priced[blob.label]
    return detect_prepared(source, inks), inks


class PriceTests(TestCase):
    def test_without_the_library_the_body_score_prices_as_before(self):
        blob = Blob(1, 0, 0, 10, 10, 100, body_score=11)
        self.assertEqual((blob.cost_as_body, blob.cost_as_mark), (3, 6))

    def test_the_librarys_role_is_free_and_the_other_costs_its_confidence(self):
        blob = Blob(1, 0, 0, 10, 10, 100, body_score=14, library_role="mark", library_confidence=1.0)
        self.assertEqual((blob.cost_as_mark, blob.cost_as_body), (0, SURE_PRICE))
        # Sure from SURE_CONFIDENCE up; below it, in proportion.
        self.assertEqual(replace(blob, library_confidence=SURE_CONFIDENCE).cost_as_body, SURE_PRICE)
        self.assertEqual(replace(blob, library_confidence=SURE_CONFIDENCE / 4).cost_as_body, SURE_PRICE // 4)

    def test_a_missing_paw_costs_the_words_own_weight(self):
        self.assertEqual(price_off_count(2, 2, 17), 0)
        self.assertEqual(price_off_count(1, 2, COUNT_WEIGHT), COUNT_WEIGHT)
        self.assertEqual(price_off_count(1, 2, 17), 17)
        self.assertEqual(price_off_count(1, 3, 17), 34)
        self.assertEqual(price_off_count(3, 2, 8), COUNT_WEIGHT)  # a PAW too many is never explained


class TouchingPairTests(TestCase):
    """One word of three PAWs whose ink shows two letters and a mark — two of its
    letters printed touching."""

    def setUp(self):
        self.lines = [line([50, 150], marks=[110])]
        self.stream = words([3])

    def mark_label(self, inks):
        return min(inks[0].components, key=lambda blob: blob.area).label

    def test_the_body_score_promotes_the_mark_to_make_up_the_count(self):
        result, inks = read(self.lines, self.stream)
        mark = self.mark_label(inks)
        self.assertEqual(next(c.role for c in result.lines[0].components if c.id == mark), "body")
        self.assertEqual(result.lines[0].deviations, 0)

    def test_a_sure_library_keeps_the_mark_and_leaves_the_word_short(self):
        _, inks = read(self.lines, self.stream)
        result, _ = read(self.lines, self.stream, priced={self.mark_label(inks): ("mark", 0.9)})
        mark = self.mark_label(inks)
        self.assertEqual(next(c.role for c in result.lines[0].components if c.id == mark), "mark")
        self.assertEqual(result.lines[0].deviations, 1)

    def test_an_unsure_library_still_bends(self):
        _, inks = read(self.lines, self.stream)
        result, _ = read(self.lines, self.stream, priced={self.mark_label(inks): ("mark", 0.02)})
        mark = self.mark_label(inks)
        self.assertEqual(next(c.role for c in result.lines[0].components if c.id == mark), "body")


class ShortagePlacementTests(TestCase):
    """Two words of two PAWs each over three letters: one of them came up short, and
    the cheaper missing PAW — a join likely to touch — says which."""

    def bodies_per_word(self, weights):
        result, _ = read([line([50, 150, 250])], words([2, 2], weights))
        return [len(box.components) for box in result.lines[0].words]

    def test_the_shortage_goes_where_a_join_is_likely_to_touch(self):
        self.assertEqual(self.bodies_per_word([17, COUNT_WEIGHT]), [1, 2])
        self.assertEqual(self.bodies_per_word([COUNT_WEIGHT, 17]), [2, 1])


def read_with(lines, stream, set_blob):
    """The engine's reading, ``set_blob(blob, place)`` called on every blob first —
    ``place`` its index from the right (blobs are in the cropped line's pixels)."""
    source = WordBoundaryInput(lines, stream, ijam="ignore")
    inks = [analyse_line(item) for item in lines]
    for ink in inks:
        split_separators(ink, None)
        for place, blob in enumerate(sorted(ink.components, key=lambda blob: -blob.x)):
            set_blob(blob, place)
    return detect_prepared(source, inks)


class LibraryCountTests(TestCase):
    """Two words of two pieces each, printed as three bodies: the first word's pieces
    touch. Which word is short is anyone's guess — unless the library says."""

    lines = (line([300, 200, 100]),)

    def test_a_body_the_library_says_is_two_pieces_closes_its_word(self):
        def two_pieces(blob, place):
            if place == 0:
                blob.library_paws, blob.library_paws_price = 2, SURE_PRICE

        result = read_with(list(self.lines), words([2, 2]), two_pieces)
        (outcome,) = result.lines
        self.assertEqual(outcome.status, "exact")
        boxes = [box for box in outcome.words if box.word_id is not None]
        self.assertEqual([len(box.components) for box in boxes], [1, 2])

    def test_without_it_the_count_cannot_close(self):
        result = read_with(list(self.lines), words([2, 2]), lambda blob, place: None)
        self.assertNotEqual(result.lines[0].status, "exact")


def pieced(*pieces):
    """One word for each tuple of pieces, its count from them."""
    return [
        WordInput(f"w{i}", len(parts), 0, 0, "7:82", 100 + i, pieces=tuple(parts)) for i, parts in enumerate(pieces)
    ]


def boxes_of(result):
    return {box.word_id: set(box.components) for box in result.lines[0].words if box.word_id is not None}


class PinTests(TestCase):
    """A body the library is sure of is pinned to its pieces (``Blob.library_key``)."""

    def test_a_pinned_body_stays_at_its_pieces(self):
        # Three words of one piece, four bodies: one is extra. The pin says which body
        # is the second word's piece.
        stream = pieced(("با",), ("سم",), ("لك",))
        labels: dict[int, int] = {}

        def pin(blob, place):
            labels[place] = blob.label
            if place == 2:
                blob.library_key = ("سم",)

        result = read_with([line([330, 250, 170, 90])], stream, pin)
        self.assertIn(labels[2], boxes_of(result)[stream[1].id])

    def test_a_piece_two_words_share_is_pinned_by_their_order(self):
        # يد ... قل ... يد: both يد bodies pinned alike; the order puts each in its word.
        stream = pieced(("يد",), ("قل",), ("يد",))
        labels: dict[int, int] = {}

        def pin(blob, place):
            labels[place] = blob.label
            blob.library_key = {0: ("يد",), 2: ("قل",), 3: ("يد",)}.get(place)

        boxes = boxes_of(read_with([line([330, 250, 170, 90])], stream, pin))
        self.assertEqual(boxes[stream[0].id], {labels[0]})
        self.assertEqual(boxes[stream[1].id], {labels[2]})
        self.assertEqual(boxes[stream[2].id], {labels[3]})

    def test_pins_stop_the_shift_a_touching_pair_starts(self):
        # لاكن's two pieces printed touching, then قل, هو, and a stray blob. Counting
        # alone gives لاكن the قل body as its second piece and shifts every word after
        # it; pinned, قل and هو stay put and لاكن is one piece short.
        stream = pieced(("لا", "كن"), ("قل",), ("هو",))
        lines = [line([330, 250, 170, 90])]
        labels: dict[int, int] = {}

        def remember(blob, place):
            labels[place] = blob.label

        shifted = boxes_of(read_with(lines, stream, remember))
        self.assertEqual(shifted[stream[0].id], {labels[0], labels[1]})

        def pin(blob, place):
            labels[place] = blob.label
            blob.library_key = {1: ("قل",), 2: ("هو",)}.get(place)

        pinned = boxes_of(read_with(lines, stream, pin))
        self.assertEqual(pinned[stream[0].id], {labels[0]})
        self.assertEqual(pinned[stream[1].id], {labels[1]})
        self.assertEqual(pinned[stream[2].id], {labels[2]})

    def test_leaving_a_pinned_body_out_costs_the_pin_price(self):
        record = ParseRecord(cost=0, ends=(), groups=(), current_group=(), body_mask=0)
        blob = Blob(1, 10, 0, 30, 20, 600, body_score=14)
        plain = leave_body_out(record, blob).cost
        blob.library_key = ("قل",)
        self.assertEqual(leave_body_out(record, blob).cost - plain, PIN_PRICE)

    def test_a_pin_checks_the_pieces_it_would_take(self):
        blob = Blob(1, 10, 0, 30, 20, 600, body_score=14)
        blob.library_key = ("كن",)
        (word,) = pieced(("لا", "كن"))
        self.assertEqual(price_pin(blob, word, 1, 1), 0)
        self.assertEqual(price_pin(blob, word, 0, 1), PIN_PRICE)
        self.assertEqual(price_pin(blob, replace(word, pieces=()), 0, 1), 0)


class UnclaimedRoleTests(TestCase):
    """A blob no word took: a mark, unless the library is sure it is a letter."""

    def roles(self, confidence: float) -> str | None:
        blob = Blob(1, 0, 0, 20, 24, 200, body_score=14, library_role="body", library_confidence=confidence)
        blob.preferred = "body"  # it crosses the writing line, as a hamza under its alef does
        ink = SimpleNamespace(components=[blob], bodies=[], marks=[])
        parsed = LineParse(status="exact", reason=None, next_word=None, alignment_cost=None, end_sequences=0)
        apply_parse_roles(cast(LineInk, ink), parsed)
        return blob.role

    def test_a_letter_hardly_surer_than_a_mark_is_a_mark(self):
        self.assertEqual(self.roles(UNCLAIMED_LETTER_CONFIDENCE / 2), "mark")

    def test_a_sure_letter_stays_a_letter(self):
        self.assertEqual(self.roles(UNCLAIMED_LETTER_CONFIDENCE * 2), "body")
