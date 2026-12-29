"""What changed around a page's Ink is said, and never stops the reviewer."""

import io
import uuid
from unittest import mock

import numpy as np
from django.test import SimpleTestCase
from PIL import Image

from api.models import Line, LineWord
from api.services import cloning, coordinates, editing, export
from api.services.calibration_batch import decide_batch_page_when_reached
from api.services.calibration_places import find_blobs_again, match_places
from api.services.exports import export_page
from api.tests.helpers import default_user
from api.tests.test_calibration_api import (
    BODIES,
    DOT,
    FUSED,
    LINE_TOPS,
    STRAY,
    CalibrationApiTestCase,
    CrossingTestCase,
    _drawn_page,
    drawn_pages,
)


class ChangesTestCase(CalibrationApiTestCase):
    def cut_line_otherwise(self, page: int = 1, line_number: int = 1, by: int = 4) -> None:
        """What the Lines step does: the line's box grows by some rows, above and below."""
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=page, line_number=line_number)
        box = {"x": line.bbox_x, "y": line.bbox_y - by, "w": line.bbox_w, "h": line.bbox_h + 2 * by}
        editing.save_finalize(
            user=default_user(),
            mushaf_id=self.mushaf.id,
            page_number=page,
            line_edits=[{"line_number": line_number, "bbox_override": box}],
        )

    def save_lines_again(self, page: int = 1, **changes) -> None:
        """What saving the page in Review does: every line is a new row."""
        for line in Line.objects.filter(page__mushaf=self.mushaf, page__page_number=page):
            segments = list(line.segments.all())
            line.delete()
            line.pk = uuid.uuid4()
            line.save(force_insert=True)
            for segment in segments:
                segment.pk, segment.line = uuid.uuid4(), line
                for name, value in changes.items():
                    setattr(segment, name, value(getattr(segment, name)))
                segment.save(force_insert=True)

    def keep(self, page: int, signature: str | None = None):
        signature = signature or self.document(page)["changes"]["signature"]
        return self.client.post(self.url(page, "/keep"), {"signature": signature}, content_type="application/json")

    def words(self, page: int = 1) -> list[tuple]:
        rows = LineWord.objects.filter(line__page__mushaf=self.mushaf, line__page__page_number=page)
        return list(rows.order_by("line__line_number", "position").values_list("word_id", "start_x", "end_x"))


class OwnLineTests(ChangesTestCase):
    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def test_a_changed_line_is_named_and_nothing_is_refused(self):
        self.cut_line_otherwise()
        document = self.document(1)
        self.assertEqual((document["stale"], document["needs_processing"]), (True, False))
        changes = document["changes"]
        self.assertEqual((changes["lines"], changes["every_line"], changes["ayat_differ"]), ([1], False, False))

        body = self.draft(document)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark", marks=["fatha"])
        preview = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(preview.status_code, 200, preview.content)
        saved = self.put(1, body)
        self.assertEqual(saved.status_code, 200, saved.content)
        # A save is work in progress: the notice stays until the page is kept or confirmed.
        self.assertTrue(saved.json()["stale"])
        self.assertEqual(self.confirm(1, self.draft(saved.json())).status_code, 200)

    def test_confirming_settles_the_changes(self):
        self.cut_line_otherwise()
        self.assertEqual(self.confirm(1, self.draft(self.document(1))).status_code, 200)
        document = self.document(1)
        self.assertEqual((document["stale"], document["changes"]["lines"]), (False, []))
        # It may still be processed again, by whoever wants the new cut read.
        self.assertTrue(document["can_process_again"])
        self.assertEqual(self.process(1).status_code, 202)
        self.assertFalse(self.document(1)["can_process_again"])

    def test_keeping_the_page_ends_the_notice_until_the_next_change(self):
        self.confirm(1, self.draft(self.doc))
        self.cut_line_otherwise()
        kept = self.keep(1)
        self.assertEqual(kept.status_code, 200, kept.content)
        self.assertFalse(kept.json()["stale"])
        # The approval is the one it had.
        self.assertEqual((kept.json()["revision"], kept.json()["confirmed_revision"]), (2, 2))
        self.cut_line_otherwise(line_number=2)
        self.assertEqual(self.document(1)["changes"]["lines"], [2])
        self.cut_line_otherwise(line_number=1)
        self.assertEqual(self.document(1)["changes"]["lines"], [1, 2])

    def test_a_change_made_after_the_notice_was_shown_is_not_accepted_unseen(self):
        self.cut_line_otherwise()
        shown = self.document(1)["changes"]["signature"]
        self.cut_line_otherwise(line_number=2)
        self.assertEqual(self.keep(1, shown).status_code, 409)
        self.assertEqual(self.document(1)["changes"]["lines"], [1, 2])

    def test_lines_saved_again_in_review_get_their_words_back(self):
        self.confirm(1, self.draft(self.doc))
        words = self.words()
        self.assertTrue(words)
        self.save_lines_again()
        self.assertEqual(self.words(), [])
        changes = self.document(1)["changes"]
        self.assertEqual((changes["every_line"], changes["ayat_differ"]), (True, False))
        self.assertEqual(self.keep(1).status_code, 200)
        self.assertEqual(self.words(), words)
        self.assertFalse(self.document(1)["stale"])
        # Saved again: the words are gone again, so it is said again.
        self.save_lines_again()
        self.assertTrue(self.document(1)["stale"])
        self.assertEqual(self.confirm(1, self.draft(self.document(1))).status_code, 200)
        self.assertEqual(self.words(), words)

    def test_other_ayat_are_told_apart_from_other_boxes(self):
        self.save_lines_again(aya_number=lambda number: number + 1)
        self.assertTrue(self.document(1)["changes"]["ayat_differ"])

    def test_a_line_that_is_gone_is_said_and_can_be_kept(self):
        self.confirm(1, self.draft(self.doc))
        Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=2).delete()
        changes = self.document(1)["changes"]
        self.assertEqual((changes["lines"], changes["ayat_differ"]), ([2], True))
        self.assertFalse(self.keep(1).json()["stale"])

    def test_a_batch_leaves_a_draft_that_was_kept(self):
        self.cut_line_otherwise()
        self.assertEqual(decide_batch_page_when_reached(self.mushaf, 1, refresh=False)[0], "stale")
        self.keep(1)
        self.assertEqual(decide_batch_page_when_reached(self.mushaf, 1, refresh=False)[0], "current")

    def test_a_copy_keeps_what_was_accepted(self):
        self.cut_line_otherwise()
        self.keep(1)
        copy = cloning.duplicate(self.mushaf, owner=self.mushaf.owner)
        document = self.client.get(f"/api/mushafs/{copy.id}/pages/1/calibration").json()
        self.assertEqual((document["stale"], document["can_process_again"]), (False, True))

    def test_only_the_owner_keeps_a_page(self):
        self.client.logout()
        self.assertEqual(self.keep(1, "x").status_code, 401)


class ProcessAgainTests(ChangesTestCase):
    def test_the_decisions_follow_the_ink_onto_a_line_cut_otherwise(self):
        self.process(1)
        self.doc = self.document(1)
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark", marks=["ijamDot"])
        self.draft_blob(body, 0, BODIES[1][0])["flag"] = "uncertain"
        self.put(1, body)
        self.cut_line_otherwise()
        self.assertEqual(self.process(1).status_code, 202)
        fresh = self.document(1)
        self.assertNotEqual(fresh["lines"][0]["snapshot_id"], self.doc["lines"][0]["snapshot_id"])
        dot = self.blob_at(fresh["lines"][0], DOT[0])
        self.assertEqual((dot["decided"], dot["decision_source"]), ({"paws": [], "marks": ["ijamDot"]}, "human"))
        self.assertEqual(self.blob_at(fresh["lines"][0], BODIES[1][0])["flag"], "uncertain")

    def test_a_knife_cut_is_made_again_on_a_line_cut_otherwise(self):
        top = LINE_TOPS[0]
        with drawn_pages(fused_page=1):
            self.client.post(self.url(1, "/process"))
            self.doc = self.document(1)
            body = self.draft(self.doc)
            blob = self.decide(self.draft_blob(body, 0, FUSED[0]), "body")
            blob.update(ownership_explicit=True, allocations=[{"word_id": word, "paws": 1} for word in (2, 3)])
            blob["cut"] = {"lines": [[470, top + 2, 470, top + 38]], "owners": [2, 3]}
            saved = self.put(1, {**body, "realign": True})
            self.assertEqual(saved.status_code, 200, saved.content)
            self.cut_line_otherwise()
            self.client.post(self.url(1, "/process"))
        cut = self.blob_at(self.document(1)["lines"][0], FUSED[0])["cut"]
        self.assertEqual(cut["pieces"], self.blob_at(saved.json()["lines"][0], FUSED[0])["cut"]["pieces"])


class EraseOnChangedLineTests(ChangesTestCase):
    def setUp(self):
        super().setUp()
        with drawn_pages(stray=True):
            self.client.post(self.url(1, "/process"))
        self.doc = self.document(1)
        body = self.draft(self.doc)
        self.draft_blob(body, 0, STRAY[0])["erased"] = True
        self.assertEqual(self.put(1, body).status_code, 200)

    def is_drawn(self, left: int, *, shift: int = 0) -> bool:
        """Whether the mark at page x ``left`` shows in line 1's exported image, the PDF
        page printed ``shift`` pixels lower than the erase was made on."""
        picture = io.BytesIO()
        drawn = _drawn_page(stray=True)
        page_image = Image.new("RGB", drawn.size, "white")
        page_image.paste(drawn, (0, shift))
        page_image.save(picture, format="PNG")
        with mock.patch("api.services.page_images.open_images.render_page_from", return_value=picture.getvalue()):
            export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        with line.line_png.open("rb") as handle:
            alpha = np.asarray(Image.open(handle).convert("RGBA").getchannel("A"))
        x, y = export.find_line_image_origin(line, coordinates.page_column(line.page))
        return bool(alpha[LINE_TOPS[0] + 2 + shift - y, left + 2 - x])

    def test_an_erase_holds_in_the_image_of_a_line_cut_otherwise(self):
        self.cut_line_otherwise()
        self.assertEqual((self.is_drawn(STRAY[0]), self.is_drawn(DOT[0])), (False, True))

    def test_an_erase_holds_on_lines_saved_again(self):
        self.save_lines_again()
        self.assertEqual((self.is_drawn(STRAY[0]), self.is_drawn(DOT[0])), (False, True))

    def test_an_erase_whose_ink_is_not_there_cuts_nothing(self):
        self.assertTrue(self.is_drawn(STRAY[0], shift=6))


class NeighbourTests(CrossingTestCase, ChangesTestCase):
    """Aya 6 runs from page 1's second line onto page 2's first: page 1's context."""

    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def confirm_page_2(self, role: str | None = None):
        self.doc = self.document(2)
        body = self.draft(self.doc, acknowledge_exceptions=True)
        if role is not None:
            self.decide(self.draft_blob(body, 0, DOT[0]), role)
        self.assertEqual(self.confirm(2, body).status_code, 200)

    def preview(self, page: int):
        return self.client.post(
            self.url(page, "/preview"), self.draft(self.document(page)), content_type="application/json"
        )

    def test_a_changed_neighbour_is_named_and_nothing_is_refused(self):
        self.cut_line_otherwise(page=2)
        document = self.document(1)
        self.assertEqual((document["stale"], document["context_stale"]), (False, True))
        self.assertEqual((document["changes"]["lines"], document["changes"]["pages"]), ([], [2]))
        self.assertEqual(self.preview(1).status_code, 200)
        self.assertEqual(self.put(1, self.draft(document, realign=True)).status_code, 200)
        self.assertFalse(self.keep(1).json()["context_stale"])

    def test_a_neighbour_confirmed_as_it_was_read_is_no_change(self):
        self.process(2)
        self.confirm_page_2()
        self.assertFalse(self.document(1)["context_stale"])

    def test_a_neighbour_that_gives_a_shared_word_other_ink_is_a_change(self):
        self.process(2)
        self.confirm_page_2(role="body")
        self.assertTrue(self.document(1)["context_stale"])

    def test_two_pages_that_share_an_aya_do_not_flag_each_other_for_ever(self):
        self.process(2)
        self.confirm(1, self.draft(self.doc, acknowledge_exceptions=True))
        self.confirm_page_2()
        # The Lines step changes the line both read; both say so, and both are confirmed.
        self.cut_line_otherwise(page=2)
        self.assertEqual((self.document(2)["stale"], self.document(1)["context_stale"]), (True, True))
        self.confirm_page_2()
        self.confirm(1, self.draft(self.document(1), acknowledge_exceptions=True))
        for page in (1, 2):
            document = self.document(page)
            self.assertEqual((page, document["stale"], document["context_stale"]), (page, False, False))

    def test_a_neighbour_saved_again_as_it_was_is_no_change(self):
        self.save_lines_again(page=2)
        self.assertFalse(self.document(1)["context_stale"])


class PlaceTests(SimpleTestCase):
    def test_lines_are_paired_by_the_place_they_share_most(self):
        old = {"a": (100, 40), "b": (150, 40), "c": (300, 40)}
        new = {"x": (96, 48), "y": (146, 48), "z": (400, 40)}
        self.assertEqual(match_places(old, new), {"a": "x", "b": "y"})

    def test_a_blob_is_the_one_that_covers_the_same_place(self):
        def box(ident, x, w):
            return {"id": ident, "x": x, "y": 10, "w": w, "h": 20}

        earlier = [box(1, 100, 30), box(2, 200, 8), box(3, 300, 40)]
        # A dot one pixel wider is the same dot; two blobs joined into one are new ink.
        fresh = [box(7, 100, 30), box(8, 200, 9), box(9, 300, 90)]
        self.assertEqual({key: blob["id"] for key, blob in find_blobs_again(fresh, earlier).items()}, {7: 1, 8: 2})

    def test_another_page_in_the_same_place_is_not_the_same_ink(self):
        earlier = [{"id": n, "x": 100 * n, "y": 0, "w": 20, "h": 20} for n in range(5)]
        fresh = [{"id": n, "x": 100 * n + (0 if n == 0 else 50), "y": 0, "w": 20, "h": 20} for n in range(5)]
        self.assertEqual(find_blobs_again(fresh, earlier), {})
