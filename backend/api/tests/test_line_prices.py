"""What the library says before a line search: which bodies are pinned, and to what."""

from types import SimpleNamespace
from typing import cast
from unittest import mock

from django.test import SimpleTestCase

from api.models import CalibrationSnapshot
from api.services import line_prices
from api.services.line_prices import PIN_MARGIN, PIN_SHARE, find_pin, list_span_keys, price_blobs_by_library_keys
from core.text.contents import ContentsKey
from core.word_boundary.ink import Blob
from core.word_boundary.library import Library

LIMIT = 0.27


def key(*pieces: str) -> ContentsKey:
    return ContentsKey(tuple(pieces), ())


class FindPinTests(SimpleTestCase):
    def test_a_near_key_clearly_ahead_of_the_rest_is_a_pin(self):
        self.assertEqual(find_pin({key("يد"): 0.05, key("بد"): 0.05 + PIN_MARGIN}, LIMIT), ("يد",))

    def test_a_key_not_near_enough_is_no_pin(self):
        self.assertIsNone(find_pin({key("يد"): PIN_SHARE * LIMIT + 0.01, key("قل"): 0.5}, LIMIT))

    def test_a_key_too_close_to_a_rival_is_no_pin(self):
        self.assertIsNone(find_pin({key("يد"): 0.05, key("بد"): 0.05 + PIN_MARGIN / 2}, LIMIT))

    def test_the_nearest_mark_is_a_rival_too(self):
        near = {key("ء"): 0.05, key("قل"): 0.5}
        self.assertEqual(find_pin(near, LIMIT, nearest_mark=0.05 + PIN_MARGIN), ("ء",))
        self.assertIsNone(find_pin(near, LIMIT, nearest_mark=0.05 + PIN_MARGIN / 2))
        self.assertIsNone(find_pin(near, LIMIT, nearest_mark=0.04))

    def test_a_key_of_two_pieces_is_pinned_whole(self):
        self.assertEqual(find_pin({key("إ", "لا"): 0.04, key("إ"): 0.2}, LIMIT), ("إ", "لا"))


class SpanKeyTests(SimpleTestCase):
    def test_a_piece_two_words_share_is_one_key_and_runs_stay_inside_a_word(self):
        keys = list_span_keys([{"text": "بِأَيْدِيهِمْ", "id": 1}, {"text": "أَيْدِيهِمْ", "id": 2}])
        self.assertEqual(keys.count(key("يد")), 1)
        self.assertIn(key("بأ", "يد", "يهم"), keys)
        self.assertNotIn(key("يهم", "أ"), keys)


class PriceBlobsTests(SimpleTestCase):
    """Only bodies nobody decided are pinned."""

    def read(
        self, blobs: list[Blob], distances: dict[int, dict[ContentsKey, float]], marks: dict[int, float] | None = None
    ) -> None:
        marks = marks or {}
        library = SimpleNamespace(
            refs=[object()],
            limit=LIMIT,
            compare_with_keys=lambda features, keys: [distances[ident] for ident in features],
            roles_of=lambda features: [{"nearest_mark": marks.get(ident, 1.0)} for ident in features],
        )
        ink = SimpleNamespace(components=blobs)
        with mock.patch.object(line_prices.snapshots, "blob_features", lambda _: {b.label: b.label for b in blobs}):
            price_blobs_by_library_keys(
                [({"snapshot_id": "s"}, ink)],
                {"s": cast(CalibrationSnapshot, object())},
                [{"text": "قُلْ هُوَ", "id": 1}],
                cast(Library, library),
            )

    def blob(self, label: int) -> Blob:
        return Blob(label, 10 * label, 0, 30, 20, 600, body_score=14)

    def test_a_free_body_is_pinned_and_a_decided_one_never(self):
        free, locked, assigned = self.blob(1), self.blob(2), self.blob(3)
        locked.locked_role = "body"
        assigned.assigned_word_id = 1
        sure = {key("قل"): 0.03, key("هو"): 0.3}
        self.read([free, locked, assigned], {1: sure, 2: sure, 3: sure})
        self.assertEqual(free.library_key, ("قل",))
        self.assertIsNone(locked.library_key)
        self.assertIsNone(assigned.library_key)

    def test_a_blob_almost_as_near_a_mark_is_never_pinned_as_a_body(self):
        # A hamza under its alef: nearest the ء piece, and a hamza mark a hair further.
        hamza = self.blob(1)
        self.read([hamza], {1: {key("ء"): 0.2, key("قل"): 0.5}}, marks={1: 0.21})
        self.assertIsNone(hamza.library_key)

    def test_pieces_printed_as_one_below_the_pin_bar_keep_their_free_count(self):
        body = self.blob(1)
        self.read([body], {1: {key("قل", "هو"): 0.2, key("قل"): 0.24}})
        self.assertIsNone(body.library_key)
        self.assertEqual(body.library_paws, 2)
