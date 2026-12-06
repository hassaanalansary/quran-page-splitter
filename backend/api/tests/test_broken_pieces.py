"""A broken piece: one letter or mark printed as two blobs, the smaller flagged broken.

It is part of what its main blob holds: it counts none of its word's pieces, it is read
as the part a person named, and neither part teaches the library or the habit counts.
"""

from typing import Any

from django.test import SimpleTestCase

from api.services import calibration
from api.services.blob_contents import write_decided, write_reading
from api.services.calibration_examples import find_parts_of_broken_pieces
from api.services.habit_counts import list_word_blobs
from api.services.page_reader import read_words_of_row
from core.text.contents import ContentsKey
from core.word_boundary.habits import make_empty_habit_counts
from core.word_boundary.ink import Blob
from core.word_boundary.library import build_library

#: فَلَا on its own: one piece, a fatha on each of its first two letters.
REFERENCES = {1: {"text": "فَلَا"}, 2: {"text": "هُوَ"}}


def blob(ident: int, role: str, x: int, y: int, w: int, h: int, word: int, **extra) -> dict:
    found = {
        "id": ident,
        "role": role,
        "initial_role": role,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "area": w * h // 2,
        "allocations": [{"word_id": word, "paws": 1 if role == "body" else 0}],
        "ownership_explicit": False,
        "decided": None,
        "reading": None,
        "contents": None,
        "flag": "",
        "decision_source": "search",
    }
    found.update(extra)
    return found


class CountTests(SimpleTestCase):
    def test_a_broken_body_given_its_piece_counts_none(self):
        alef = blob(5, "body", 100, 40, 8, 30, 1)
        calibration.merge_blob_edit(
            alef,
            {
                "decided": {"paws": ["فلا"], "marks": None},
                "flag": "broken",
                "allocations": [{"word_id": 1, "paws": 1}],
                "ownership_explicit": True,
            },
            REFERENCES,
        )
        self.assertEqual(alef["allocations"], [{"word_id": 1, "paws": 0}])
        self.assertEqual(alef["flag"], "broken")

    def test_the_line_search_counts_it_none_whatever_its_letters(self):
        engine_blob = Blob(5, 0, 0, 8, 30, 100, body_score=12)
        edited = blob(5, "body", 100, 40, 8, 30, 1, flag="broken")
        write_decided(edited, ContentsKey(("فلا",), None))
        calibration.constrain_blob_to_decisions(engine_blob, edited, {}, calibration_locks=True)
        self.assertEqual((engine_blob.paw_count, engine_blob.locked_role), (0, "body"))


class ReadingTests(SimpleTestCase):
    """فَلَا with its alef printed apart, and هُوَ beside it."""

    def read(self, alef_flag: str) -> dict[object, dict]:
        alef = blob(5, "body", 196, 40, 8, 30, 1, flag=alef_flag)
        if alef_flag:
            alef["allocations"] = [{"word_id": 1, "paws": 0}]
            write_decided(alef, ContentsKey(("فلا",), None))
        row: dict[str, Any] = {
            "snapshot_id": "s",
            "band": [40, 60],
            "blobs": [
                blob(1, "body", 205, 40, 55, 20, 1),
                alef,
                blob(10, "mark", 245, 20, 12, 6, 1),
                blob(11, "mark", 215, 20, 12, 6, 1),
                blob(2, "body", 100, 40, 60, 20, 2),
                blob(12, "mark", 140, 20, 12, 6, 2),
                blob(13, "mark", 110, 20, 12, 6, 2),
            ],
            "words": [{"word_id": 1, "start_x": 260, "end_x": 196}, {"word_id": 2, "start_x": 160, "end_x": 100}],
        }
        read_words_of_row(
            row, {}, build_library([]), make_empty_habit_counts(), REFERENCES, {}, ijam=False, follows_text=True
        )
        found: dict[object, dict] = {item["id"]: item for item in row["blobs"]}
        found["word"] = row["words"][0]
        return found

    def test_the_main_body_holds_the_piece_and_the_broken_part_is_read_as_part_of_it(self):
        read = self.read("broken")
        self.assertEqual(read[1]["reading"]["paws"], ["فلا"])
        self.assertEqual(read[5]["reading"]["paws"], ["فلا"])
        self.assertNotIn(5, read["word"]["doubtful"])

    def test_unflagged_the_alef_is_a_body_too_many(self):
        read = self.read("")
        self.assertNotEqual(read[5]["reading"]["paws"], ["فلا"])

    def test_a_broken_mark_is_read_as_its_type_and_the_check_counts_the_mark_once(self):
        tail = blob(14, "mark", 247, 26, 6, 4, 1, flag="broken")
        write_decided(tail, ContentsKey((), ("fatha",)))
        row = {
            "snapshot_id": "s",
            "band": [40, 60],
            "blobs": [
                blob(1, "body", 205, 40, 55, 20, 1),
                blob(10, "mark", 245, 20, 12, 6, 1),
                tail,
                blob(11, "mark", 215, 20, 12, 6, 1),
            ],
            "words": [{"word_id": 1, "start_x": 260, "end_x": 205}],
        }
        read_words_of_row(
            row, {}, build_library([]), make_empty_habit_counts(), REFERENCES, {}, ijam=False, follows_text=True
        )
        self.assertEqual(tail["reading"]["marks"], ["fatha"])
        self.assertEqual(row["words"][0]["check"]["extra"], [])


class TeachingTests(SimpleTestCase):
    def line(self, part: tuple[str, ...] | None) -> dict:
        main = blob(1, "body", 205, 40, 55, 20, 1)
        write_reading(main, ContentsKey(("فلا",), ()))
        alef = blob(5, "body", 196, 40, 8, 30, 1, flag="broken")
        if part:
            write_decided(alef, ContentsKey(part, None))
        other = blob(2, "body", 100, 40, 60, 20, 2)
        write_reading(other, ContentsKey(("هو",), ()))
        fatha = blob(10, "mark", 245, 20, 12, 6, 1)
        write_reading(fatha, ContentsKey((), ("fatha",)))
        return {"blobs": [main, alef, other, fatha]}

    def test_a_broken_piece_and_the_body_holding_its_piece_teach_nothing(self):
        self.assertEqual(find_parts_of_broken_pieces(self.line(("فلا",))), {1, 5})

    def test_a_broken_piece_whose_piece_nobody_named_keeps_every_body_of_its_word_out(self):
        self.assertEqual(find_parts_of_broken_pieces(self.line(None)), {1, 5})

    def test_the_habit_counts_never_see_a_broken_piece(self):
        owned = list_word_blobs(self.line(("فلا",)))
        self.assertEqual([item["id"] for item in owned[1]], [1, 10])
