"""The page reader's own rules around the word reader: overruled pins, and a mark handed
to the neighbour whose text names it."""

from django.test import SimpleTestCase

from api.services.blob_contents import write_decided, write_reading
from api.services.page_reader import find_overruled_pins, read_words_of_row
from core.text.contents import ContentsKey
from core.word_boundary.habits import make_empty_habit_counts
from core.word_boundary.library import build_library


def body(ident: int, read_as: tuple[str, ...], pin: list[str] | None = None) -> dict:
    blob: dict = {"id": ident, "role": "body", "decided": None, "reading": None, "contents": None}
    if pin is not None:
        blob["pin"] = pin
    write_reading(blob, ContentsKey(read_as, ()))
    return blob


class OverruledPinTests(SimpleTestCase):
    def test_a_body_read_as_other_pieces_than_its_pin_is_doubtful(self):
        blobs = [body(1, ("يد",), pin=["يد"]), body(2, ("بأ", "يد"), pin=["بأ"]), body(3, ("ثم",))]
        self.assertEqual(find_overruled_pins(blobs), {2})

    def test_a_person_who_spelled_the_body_is_never_doubted(self):
        blob = body(1, ("بأ", "يد"), pin=["بأ"])
        write_decided(blob, ContentsKey(("بأ", "يد"), ()))
        self.assertEqual(find_overruled_pins([blob]), set())


def blob(ident: int, role: str, x: int, y: int, w: int, h: int, word: int, *, placed: bool = False) -> dict:
    return {
        "id": ident,
        "role": role,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "area": w * h // 2,
        "allocations": [{"word_id": word, "paws": 1 if role == "body" else 0}],
        "ownership_explicit": placed,
        "decided": None,
        "reading": None,
        "contents": None,
    }


class HandOverTests(SimpleTestCase):
    """مَا then بِهِ: the kasra under بِهِ's ب sits by مَا's ink, and the geometry gave it
    to مَا, whose text has no kasra."""

    def read(self, second: str, *, placed: bool = False) -> dict:
        stray = blob(11, "mark", 165, 70, 12, 6, 1, placed=placed)
        row = {
            "snapshot_id": "s",
            "band": [40, 60],
            "blobs": [
                blob(1, "body", 200, 40, 60, 20, 1),
                blob(2, "body", 100, 40, 80, 20, 2),
                blob(10, "mark", 240, 20, 12, 6, 1),
                stray,
                blob(12, "mark", 112, 70, 12, 6, 2),
            ],
            "words": [{"word_id": 1, "start_x": 260, "end_x": 200}, {"word_id": 2, "start_x": 180, "end_x": 100}],
        }
        references = {1: {"text": "مَا"}, 2: {"text": second}}
        read_words_of_row(
            row, {}, build_library([]), make_empty_habit_counts(), references, {}, ijam=False, follows_text=True
        )
        return stray

    def test_the_second_words_first_mark_goes_back_to_it(self):
        self.assertEqual(self.read("بِهِ")["allocations"], [{"word_id": 2, "paws": 0}])

    def test_a_mark_the_neighbour_has_no_slot_for_stays(self):
        # هُمْ names no mark below the line, so nothing takes the stray.
        self.assertEqual(self.read("هُمْ")["allocations"], [{"word_id": 1, "paws": 0}])

    def test_a_mark_a_person_placed_never_moves(self):
        self.assertEqual(self.read("بِهِ", placed=True)["allocations"], [{"word_id": 1, "paws": 0}])
