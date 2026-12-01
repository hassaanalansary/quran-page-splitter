"""The word reader: one rule for a letter, a mark, a letter with its mark, pieces as one."""

from typing import ClassVar
from unittest import TestCase

from core.text import letters_of, paws, text_marks
from core.text.contents import ContentsKey
from core.word_boundary.habits import WordHabits, count_word_habits, make_empty_habit_counts
from core.word_boundary.mark_check import FoundMark
from core.word_boundary.word_reader import BodyPiece, WordText, list_body_orders, read_word


def word_text(text: str) -> WordText:
    return WordText(letters_of(text), tuple(paws(text)), tuple(text_marks(text)))


def key(text: str) -> ContentsKey:
    bodies, marks = text.split(":")
    return ContentsKey(tuple(bodies.split("+")) if bodies else (), tuple(marks.split("+")) if marks else ())


class QalooTests(TestCase):
    """قَالُوا۟ — قا | لو | ا, a round zero on the last alef."""

    text = word_text("قَالُوا۟")
    marks: ClassVar[list[FoundMark]] = [
        FoundMark(10, 95, "above", scores={"ijamDot": 0.05, "fatha": 0.4}),
        FoundMark(11, 85, "above", scores={"fatha": 0.05, "damma": 0.4}),
        FoundMark(12, 55, "above", scores={"damma": 0.05, "fatha": 0.4}),
    ]

    def bodies(self, alef: dict[ContentsKey, float]) -> list[BodyPiece]:
        return [
            BodyPiece(1, right=100, left=70),
            BodyPiece(2, right=65, left=40),
            BodyPiece(3, right=30, left=25, distances=alef),
        ]

    def test_an_alef_that_looks_like_it_holds_its_round_zero_is_read_so(self):
        alef = {key("ا:roundZero"): 0.1, key("ا:"): 0.5}
        reading = read_word(self.text, self.bodies(alef), self.marks, width=75, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[3], key("ا:roundZero"))
        self.assertEqual(reading.keys[1], key("قا:"))
        self.assertEqual(reading.keys[11], key(":fatha"))
        self.assertEqual(reading.check.missing, [])

    def test_a_round_zero_printed_apart_stays_a_mark_of_its_own(self):
        alef = {key("ا:roundZero"): 0.5, key("ا:"): 0.1}
        ring = FoundMark(13, 27, "above", scores={"roundZero": 0.05, "sukun": 0.3})
        reading = read_word(
            self.text, self.bodies(alef), [*self.marks, ring], width=75, habits=make_empty_habit_counts()
        )
        self.assertEqual(reading.keys[3], key("ا:"))
        self.assertEqual(reading.keys[13], key(":roundZero"))

    def test_a_person_who_said_nothing_touches_is_never_overruled(self):
        alef = {key("ا:roundZero"): 0.1, key("ا:"): 0.5}
        bodies = self.bodies(alef)
        bodies[2] = BodyPiece(3, right=30, left=25, decided=key("ا:"), distances=alef)
        reading = read_word(self.text, bodies, self.marks, width=75, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[3], key("ا:"))

    def test_a_person_who_said_it_touches_is_believed_with_no_pictures_at_all(self):
        bodies = self.bodies({})
        bodies[2] = BodyPiece(3, right=30, left=25, decided=ContentsKey(("ا",), ("roundZero",)))
        reading = read_word(self.text, bodies, self.marks, width=75, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[3], key("ا:roundZero"))


class PackingTests(TestCase):
    def test_one_body_for_two_pieces_holds_both(self):
        reading = read_word(
            word_text("إِلَّا"), [BodyPiece(1, right=40, left=0)], [], width=40, habits=make_empty_habit_counts()
        )
        self.assertEqual(reading.keys[1], key("إ+لا:"))

    def test_the_hands_habit_makes_a_join_cheap(self):
        habits = make_empty_habit_counts()
        for _ in range(5):
            count_word_habits(habits, WordHabits("إلا", ("إ", "لا"), (True,), ()))
        fused = read_word(word_text("إِلَّا"), [BodyPiece(1, right=40, left=0)], [], width=40, habits=habits)
        unseen = read_word(
            word_text("إِلَّا"), [BodyPiece(1, right=40, left=0)], [], width=40, habits=make_empty_habit_counts()
        )
        self.assertLess(fused.cost, unseen.cost)

    def test_decided_letters_choose_the_packing(self):
        bodies = [BodyPiece(1, right=100, left=60, decided=key("قا+لو:")), BodyPiece(2, right=50, left=40)]
        reading = read_word(word_text("قَالُوا۟"), bodies, [], width=60, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[1], key("قا+لو:"))
        self.assertEqual(reading.keys[2], key("ا:"))

    def test_a_word_read_one_way_only_is_sure_and_two_ways_alike_is_not(self):
        habits = make_empty_habit_counts()
        # The letters alone, no marks named: only the packing decides.
        bare = WordText("قالوا", ("قا", "لو", "ا"), ())
        three = [BodyPiece(1, right=100, left=70), BodyPiece(2, right=65, left=40), BodyPiece(3, right=30, left=25)]
        clear = read_word(bare, three, [], width=75, habits=habits)
        two = [BodyPiece(1, right=100, left=55), BodyPiece(2, right=50, left=25)]
        doubtful = read_word(bare, two, [], width=75, habits=habits)
        self.assertGreater(clear.gap, doubtful.gap)
        self.assertFalse(clear.unsure)
        self.assertTrue(doubtful.unsure)


class ReadingOrderTests(TestCase):
    """وَكُنتُمْ on Shamarly page 5: the ك's stroke reaches back over the و, so the
    كنتم box's right edge (2117) lies right of the و's (2114)."""

    text = word_text("وَكُنتُمْ")
    marks: ClassVar[list[FoundMark]] = [
        FoundMark(39, 2097, "above", typed="fatha"),
        FoundMark(5, 2050, "above", typed="damma"),
        FoundMark(22, 1981, "above", typed="damma"),
        FoundMark(37, 1933, "above", typed="sukun"),
    ]

    def test_the_marks_put_the_waw_first_though_its_edge_is_not(self):
        bodies = [BodyPiece(9, right=2117, left=1900), BodyPiece(58, right=2114, left=2067)]
        reading = read_word(self.text, bodies, self.marks, width=217, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[58], key("و:"))
        self.assertEqual(reading.keys[9], key("كنتم:"))

    def test_a_persons_letters_set_the_order(self):
        bodies = [
            BodyPiece(9, right=2117, left=1900, decided=key("كنتم:")),
            BodyPiece(58, right=2114, left=2067, decided=key("و:")),
        ]
        reading = read_word(self.text, bodies, [], width=217, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[58], key("و:"))
        self.assertEqual(reading.keys[9], key("كنتم:"))

    def test_one_spelled_body_takes_its_letters_and_the_other_the_rest(self):
        bodies = [BodyPiece(9, right=2117, left=1900, decided=key("كنتم:")), BodyPiece(58, right=2114, left=2067)]
        reading = read_word(self.text, bodies, [], width=217, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[58], key("و:"))

    def test_a_box_inside_another_is_tried_both_ways_round_unless_both_are_spelled(self):
        ra = BodyPiece(1, right=100, left=60)
        alef = BodyPiece(2, right=90, left=85)
        self.assertEqual(len(list_body_orders([ra, alef], ("ر", "ا"))), 2)
        apart = BodyPiece(3, right=55, left=40)
        self.assertEqual(len(list_body_orders([ra, apart], ("ر", "ا"))), 1)
        spelled = [
            BodyPiece(1, right=100, left=60, decided=key("ر:")),
            BodyPiece(2, right=90, left=85, decided=key("ا:")),
        ]
        self.assertEqual(len(list_body_orders(spelled, ("ر", "ا"))), 1)

    def test_with_nothing_to_tell_them_apart_the_edges_win(self):
        bare = WordText("را", ("ر", "ا"), ())
        bodies = [BodyPiece(1, right=100, left=60), BodyPiece(2, right=90, left=85)]
        reading = read_word(bare, bodies, [], width=40, habits=make_empty_habit_counts())
        self.assertEqual(reading.keys[1], key("ر:"))
        self.assertEqual(reading.keys[2], key("ا:"))


class TouchingPictureTests(TestCase):
    """إِن on Shamarly page 6: plain alefs, each hamza printed apart. On line 3 the library
    put the alef 0.061 from plain alefs and 0.128 from alefs holding their hamza — sure;
    on line 12 (إِلَىٰ) 0.117 and 0.139 — a close call."""

    sure: ClassVar[dict[ContentsKey, float]] = {key("إ:"): 0.061, key("إ:hamza"): 0.128}
    close: ClassVar[dict[ContentsKey, float]] = {key("إ:"): 0.117, key("إ:hamza"): 0.139}

    text = word_text("إِن")
    marks: ClassVar[list[FoundMark]] = [
        FoundMark(68, 55, "below", scores={"kasra": 0.12, "ijamDot": 0.27}),
        FoundMark(52, 22, "above", scores={"ijamDot": 0.2, "waqfJim": 0.31}),
    ]
    hamza = FoundMark(63, 52, "below", scores={"hamza": 0.28, "kafCurl": 0.3})

    def habits(self):
        # This hand prints إ's hamza touching about half the time.
        habits = make_empty_habit_counts()
        for place in ("inside", "alone") * 5:
            count_word_habits(habits, WordHabits("إن", ("إ", "ن"), (False,), ((0, "hamza", place),)))
        return habits

    def bodies(self, alef: dict[ContentsKey, float], decided: ContentsKey | None = None) -> list[BodyPiece]:
        return [
            BodyPiece(30, right=60, left=50, decided=decided or ContentsKey(), distances=alef),
            BodyPiece(56, right=45, left=0),
        ]

    def test_a_plain_alef_made_to_hold_a_lost_hamza_is_doubtful(self):
        # The hamza's own blob went to another word: the text puts the hamza inside the
        # alef, the picture, unsure, says plain — a doubt, so the word is played first.
        reading = read_word(self.text, self.bodies(self.close), self.marks, width=60, habits=self.habits())
        self.assertEqual(reading.keys[30], key("إ:hamza"))
        self.assertIn(30, reading.doubtful)
        self.assertTrue(reading.unsure)

    def test_a_picture_sure_by_the_margin_keeps_the_alef_plain(self):
        reading = read_word(self.text, self.bodies(self.sure), self.marks, width=60, habits=self.habits())
        self.assertEqual(reading.keys[30], key("إ:"))
        self.assertNotIn(30, reading.doubtful)

    def test_with_its_hamza_in_the_word_the_alef_is_plain_and_sure(self):
        reading = read_word(
            self.text, self.bodies(self.close), [*self.marks, self.hamza], width=60, habits=self.habits()
        )
        self.assertEqual(reading.keys[30], key("إ:"))
        self.assertEqual(reading.keys[63], key(":hamza"))
        self.assertNotIn(30, reading.doubtful)

    def test_a_persons_decision_is_never_doubted(self):
        bodies = self.bodies(self.close, decided=key("إ:hamza"))
        reading = read_word(self.text, bodies, self.marks, width=60, habits=self.habits())
        self.assertEqual(reading.keys[30], key("إ:hamza"))
        self.assertNotIn(30, reading.doubtful)
