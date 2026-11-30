"""The page reader's own rules around the word reader: overruled pins."""

from django.test import SimpleTestCase

from api.services.blob_contents import write_decided, write_reading
from api.services.page_reader import find_overruled_pins
from core.text.contents import ContentsKey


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
