"""Tests for calibration review: process a page, correct it, preview, confirm, learn.

The engine is exercised for real, on a page drawn rather than rendered: every line
holds three letter-sized rectangles, a dot above the first, and a ring standing for
the aya ornament. So each line has five blobs whose roles are arithmetic — three
bodies, one mark, one ornament — and three one-PAW words that read exactly.

Two pages, the same picture on each, sura 2:

    page 1   line 1  aya 5  words 1-3        page 2   line 1  aya 7  words 7-9
             line 2  aya 6  words 4-6                 line 2  aya 8  words 10-12
"""

import io
import uuid
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import numpy as np
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image, ImageDraw

from api.models import (
    CalibrationReview,
    CalibrationRevision,
    CalibrationSettings,
    CalibrationSnapshot,
    FingerprintLibrary,
    Line,
    LinePngDpiChoices,
    LineTypeChoices,
    LineWord,
    Page,
    Segment,
    Template,
)
from api.services import bundle, cloning, coordinates, data_export, export, pdf
from api.services import calibration as calibration_service
from api.services import calibration_snapshots as snapshots
from api.services import mushaf as mushaf_service
from api.services.calibration_examples import collect_library_examples, find_confirmed_revisions
from api.services.exports import export_page
from api.services.exports.settings import read_export_settings_of_mushaf
from api.tests.helpers import ApiTestCase, default_user, make_pdf_bytes
from core.text.contents import find_role_of_key, parse_contents_key
from quran.models import Aya, CountingSystem, Rawi, Word
from quran.services import suras

#: Where each line sits on the page, and the page-x span of each of its three words,
#: right to left — the order Arabic is read in.
LINE_TOPS = (20, 100)
BODIES = ((580, 610), (460, 490), (340, 370))
DOT = (590, 596)
RING = (200, 220)
#: The second and third bodies of a line printed as one: words 2 and 3 touching.
FUSED = (340, 490)
#: Every way the evaluation can find a reading's words wrong, none of them.
NO_WORD_ERRORS = {"words_moved": 0, "words_wrong_line": 0, "words_missing": 0, "words_duplicated": 0, "words_extra": 0}


def _ring_template() -> bytes:
    image = Image.new("RGB", (RING[1] - RING[0], 20), "white")
    ImageDraw.Draw(image).rectangle([0, 0, 19, 19], outline="black", width=3)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


#: A small mark just left of the first body, over no body at all: it attaches to
#: the nearest one, and so belongs to word 1 without lying over its letter.
STRAY = (560, 566)
#: A flat stroke over every line's second body: a mark of another shape than the dot.
BAR = (465, 485)
#: A small square on the writing line just left of the first body — where a small waw
#: or ya sits after its word's heh.
SMALL = (566, 574)


def _drawn_page(
    *,
    fused: bool = False,
    ringless: tuple[int, ...] = (),
    stray: bool = False,
    bar: bool = False,
    small: bool = False,
) -> Image.Image:
    """The picture a page renders as — see the module docstring.

    ``fused`` prints the first line's second and third bodies as one blob (words 2
    and 3 touching); ``ringless`` leaves the ornament off the lines it names, for an
    aya that runs on past them.
    """
    image = Image.new("RGB", (800, 200), "white")
    draw = ImageDraw.Draw(image)
    for number, top in enumerate(LINE_TOPS, start=1):
        for left, right in (BODIES[0], FUSED) if fused and number == 1 else BODIES:
            draw.rectangle([left, top + 8, right - 1, top + 31], fill="black")
        draw.rectangle([DOT[0], top + 1, DOT[1] - 1, top + 3], fill="black")
        if stray and number == 1:
            draw.rectangle([STRAY[0], top + 1, STRAY[1] - 1, top + 3], fill="black")
        if bar:
            draw.rectangle([BAR[0], top + 2, BAR[1] - 1, top + 3], fill="black")
        if small and number == 1:
            draw.rectangle([SMALL[0], top + 19, SMALL[1] - 1, top + 30], fill="black")
        if number not in ringless:
            draw.rectangle([RING[0], top + 10, RING[1] - 1, top + 29], outline="black", width=3)
    return image


@contextmanager
def drawn_pages(
    *,
    fused_page: int | None = None,
    ringless: dict[int, tuple[int, ...]] | None = None,
    stray: bool = False,
    bar: bool = False,
    small: bool = False,
):
    """Render every page as drawn: ``fused_page`` with its first line fused, and
    ``ringless`` mapping a page number to its lines printed without an ornament."""

    def render(mushaf, page):
        return _drawn_page(
            fused=page.page_number == fused_page,
            ringless=(ringless or {}).get(page.page_number, ()),
            stray=stray and page.page_number == 1,
            bar=bar,
            small=small and page.page_number == 1,
        )

    with mock.patch("api.services.line_images.render_mushaf_page", side_effect=render):
        yield


@override_settings(PROCESS_JOBS_INLINE=True)
class CalibrationApiTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        suras.seed_reference_data()
        kufi = CountingSystem.objects.get(name="Kufi")
        Word.objects.bulk_create(
            [Word(id=n, text=f"w{n}", paw_count=1, ijam_above=0, ijam_below=0) for n in range(1, 13)]
        )
        Aya.objects.bulk_create(
            [
                Aya(counting_system=kufi, sura_id=2, number=number, start_word_id=start)
                for number, start in ((5, 1), (6, 4), (7, 7), (8, 10))
            ]
        )
        created = mushaf_service.create_mushaf(
            pdf_file=SimpleUploadedFile("m.pdf", make_pdf_bytes(2), "application/pdf"),
            name="Calibration",
            qiraa=None,
            first_quran_pdf_page=1,
            last_quran_pdf_page=None,
            owner=default_user(),
        )
        self.mushaf = mushaf_service.get_mushaf(created["mushaf"]["id"], user=default_user())
        self.mushaf.rawi = Rawi.objects.get(name="Hafs")
        self.mushaf.save(update_fields=["rawi"])
        Template.objects.create(
            mushaf=self.mushaf, type="aya_separator", image=ContentFile(_ring_template(), name="ring.png")
        )
        for page_number, ayat in ((1, (5, 6)), (2, (7, 8))):
            page = Page.objects.create(mushaf=self.mushaf, page_number=page_number, reviewed=True)
            for number, (top, aya) in enumerate(zip(LINE_TOPS, ayat, strict=True), start=1):
                line = Line.objects.create(
                    page=page,
                    line_number=number,
                    type=LineTypeChoices.TEXT,
                    sura_id=2,
                    bbox_x=100,
                    bbox_y=top,
                    bbox_w=600,
                    bbox_h=40,
                )
                Segment.objects.create(
                    line=line, segment_order=1, bbox_x=RING[0], bbox_w=700 - RING[0], has_separator=True, aya_number=aya
                )

    # -- helpers --------------------------------------------------------------
    def url(self, page: int, suffix: str = "") -> str:
        return f"/api/mushafs/{self.mushaf.id}/pages/{page}/calibration{suffix}"

    def process(self, page: int):
        with drawn_pages():
            return self.client.post(self.url(page, "/process"))

    def document(self, page: int) -> dict:
        response = self.client.get(self.url(page))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @staticmethod
    def draft(document: dict, *, request_id=None, **extra) -> dict:
        """The PUT body for a document exactly as it stands."""
        return {
            "revision": document["revision"],
            "request_id": str(request_id or uuid.uuid4()),
            "lines": [
                {
                    "snapshot_id": line["snapshot_id"],
                    "blobs": [
                        {
                            key: blob[key]
                            for key in (
                                "id",
                                "decided",
                                "ownership_explicit",
                                "flag",
                                "allocations",
                            )
                        }
                        for blob in line["blobs"]
                    ],
                }
                for line in document["lines"]
            ],
            **extra,
        }

    @staticmethod
    def blob_at(line: dict, left: int) -> dict:
        """A document line's blob by its page-x left edge."""
        return next(blob for blob in line["blobs"] if blob["x"] == left)

    def draft_blob(self, body: dict, index: int, left: int) -> dict:
        """The same blob in a PUT body, which carries ids and decisions, not geometry."""
        ident = self.blob_at(self.doc["lines"][index], left)["id"]
        return next(blob for blob in body["lines"][index]["blobs"] if blob["id"] == ident)

    def put(self, page: int, body: dict):
        return self.client.put(self.url(page), body, content_type="application/json")

    @staticmethod
    def decide(blob: dict, role: str, *, marks: list | None = None, letters: list | None = None) -> dict:
        """Say what a PUT-body blob holds, as a person does in Ink: a body whose letters
        may be left open, or a mark whose type may be."""
        if role == "mark":
            blob["decided"] = {"paws": [], "marks": marks if marks is not None else [None]}
        else:
            blob["decided"] = {"paws": letters if letters is not None else [None], "marks": marks}
        return blob

    @staticmethod
    def ornament_of(document: dict, body: dict, index: int = 0) -> dict:
        """A PUT body's ornament blob, found by the document's role for it."""
        ident = next(blob["id"] for blob in document["lines"][index]["blobs"] if blob["role"] == "ornament")
        return next(blob for blob in body["lines"][index]["blobs"] if blob["id"] == ident)

    def confirm(self, page: int, body: dict):
        return self.client.post(self.url(page, "/confirm"), body, content_type="application/json")


class ProcessTests(CalibrationApiTestCase):
    def test_processing_measures_aligns_and_records_the_prediction(self):
        response = self.process(1)
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(response.json()["job"]["state"], "completed")
        self.assertEqual(response.json()["job"]["kind"], "calibration")

        document = self.document(1)
        self.assertEqual((document["revision"], document["processed"], document["stale"]), (1, True, False))
        self.assertEqual([line["line_number"] for line in document["lines"]], [1, 2])
        self.assertEqual(document["context"], [])
        first = document["lines"][0]
        self.assertEqual(sorted(blob["role"] for blob in first["blobs"]), ["body", "body", "body", "mark", "ornament"])
        self.assertEqual([word["word_id"] for word in first["words"]], [1, 2, 3])
        # Page coordinates: each word's cut sits on its own rectangle's left edge.
        self.assertEqual([word["end_x"] for word in first["words"]], [left for left, _ in BODIES])
        self.assertEqual(first["status"], "exact")
        self.assertTrue(first["image_url"].startswith("/media/mushafs/"))

        record = CalibrationRevision.objects.get(review__mushaf=self.mushaf, review__page_number=1)
        self.assertEqual((record.kind, record.number), ("processed", 1))
        self.assertEqual(len(record.payload["frozen"]["lines"]), 2)

    def test_the_label_raster_names_every_blob_at_its_own_pixels(self):
        self.process(1)
        line = self.document(1)["lines"][0]
        snapshot = CalibrationSnapshot.objects.get(pk=line["snapshot_id"])
        raster = snapshots.read_raster(snapshot)
        origin_x, origin_y = line["bbox"]["x"], line["bbox"]["y"]
        for blob in line["blobs"]:
            centre = raster[blob["y"] - origin_y + blob["h"] // 2, blob["x"] - origin_x + blob["w"] // 2]
            if blob["role"] != "ornament":  # a ring's centre is its hole
                self.assertEqual(int(centre), blob["id"])

    def test_an_unreviewed_page_is_refused_before_a_job_exists(self):
        Page.objects.filter(mushaf=self.mushaf, page_number=1).update(reviewed=False)
        self.assertEqual(self.process(1).status_code, 422)
        self.assertFalse(CalibrationReview.objects.exists())

    def test_an_unnumbered_segment_is_refused(self):
        Segment.objects.filter(line__page__page_number=1, line__line_number=2).update(aya_number=None)
        self.assertEqual(self.process(1).status_code, 422)

    def test_processing_again_is_refused_while_the_sources_are_unchanged(self):
        self.process(1)
        self.assertEqual(self.process(1).status_code, 409)

    def test_the_first_page_has_no_examples_to_learn_from(self):
        self.process(1)
        document = self.document(1)
        self.assertEqual(document["library"]["examples"], 0)
        for blob in document["lines"][0]["blobs"]:
            self.assertIsNone(blob["proposed_role"])


class DraftTests(CalibrationApiTestCase):
    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def test_a_draft_bumps_the_revision_but_writes_no_history(self):
        response = self.put(1, self.draft(self.doc))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["revision"], 2)
        self.assertEqual(CalibrationRevision.objects.filter(review__mushaf=self.mushaf).count(), 1)

    def test_an_older_revision_is_refused(self):
        self.put(1, self.draft(self.doc))
        self.assertEqual(self.put(1, self.draft(self.doc)).status_code, 409)

    def test_a_retried_request_lands_once_and_a_reused_id_is_refused(self):
        request_id = uuid.uuid4()
        first = self.put(1, self.draft(self.doc, request_id=request_id))
        again = self.put(1, self.draft(self.doc, request_id=request_id))
        self.assertEqual((first.json()["revision"], again.json()["revision"]), (2, 2))
        changed = self.draft(self.doc, request_id=request_id)
        changed["lines"][0]["blobs"][0]["flag"] = "uncertain"
        self.assertEqual(self.put(1, changed).status_code, 409)

    def test_edits_that_do_not_match_the_page_are_refused(self):
        body = self.draft(self.doc)
        body["lines"][0]["blobs"].pop()
        self.assertEqual(self.put(1, body).status_code, 422)
        body = self.draft(self.doc)
        self.decide(self.ornament_of(self.doc, body), "body")
        self.assertEqual(self.put(1, body).status_code, 422)

    def test_a_changed_source_makes_the_draft_read_only(self):
        Segment.objects.filter(line__page__page_number=1, line__line_number=1).update(bbox_w=480)
        self.assertTrue(self.document(1)["stale"])
        self.assertEqual(self.put(1, self.draft(self.doc)).status_code, 409)

    def test_erasing_a_lines_edge_ink_in_finalize_makes_the_draft_read_only(self):
        # The snapshot is measured without the ink the line gives up, so it is a new one.
        line = Line.objects.filter(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        line.update(erase_edge_ink=True)
        self.assertTrue(self.document(1)["stale"])
        # A line that keeps its edge ink signs as it always did: nothing else goes stale.
        line.update(erase_edge_ink=False)
        self.assertFalse(self.document(1)["stale"])


class PreviewTests(CalibrationApiTestCase):
    maxDiff = None

    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def test_explicitly_unattached_mark_survives_save_preview_and_reprocess(self):
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark", marks=["fatha"]).update(
            ownership_explicit=True, allocations=[]
        )
        saved = self.put(1, body).json()
        shown = self.client.post(self.url(1, "/preview"), self.draft(saved), content_type="application/json")
        self.assertEqual(shown.status_code, 200, shown.content)
        self.assertEqual(self.blob_at(shown.json()["lines"][0], DOT[0])["allocations"], [])
        with drawn_pages():
            calibration_service.make_fresh_draft_of_page(
                self.mushaf, 1, expected_revision=saved["revision"], user=default_user()
            )
        blob = self.blob_at(self.document(1)["lines"][0], DOT[0])
        self.assertEqual(blob["allocations"], [])
        self.assertTrue(blob["ownership_explicit"])
        self.assertEqual(blob["decided"], {"paws": [], "marks": ["fatha"]})

    def test_preview_leaves_an_unedited_aya_unchanged(self):
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, BODIES[1][0]), "mark").update(allocations=[])
        shown = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(shown.status_code, 200, shown.content)
        self.assertEqual(shown.json()["lines"][1], self.doc["lines"][1])

    def test_unresolved_preview_keeps_roles_allocations_and_words(self):
        from dataclasses import replace

        from core.word_boundary.engine import detect_prepared

        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark")

        def unresolved(*args, **kwargs):
            result = detect_prepared(*args, **kwargs)
            return replace(
                result,
                lines=[
                    replace(line, status="unresolved", reason="human-constraints", words=[]) for line in result.lines
                ],
            )

        with mock.patch.object(calibration_service, "detect_prepared", side_effect=unresolved):
            shown = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(shown.status_code, 200, shown.content)
        row = shown.json()["lines"][0]
        self.assertEqual(row["status"], "unresolved")
        self.assertEqual(row["words"], self.doc["lines"][0]["words"])
        self.assertEqual(
            [b["allocations"] for b in row["blobs"]], [b["allocations"] for b in self.doc["lines"][0]["blobs"]]
        )

    def test_a_human_lock_is_obeyed_and_nothing_is_stored(self):
        body = self.draft(self.doc)
        middle = self.draft_blob(body, 0, BODIES[1][0])
        # A mark carries no PAW, so the body's share of word 2 goes with its role —
        # the server refuses a mark that still claims one (see the next test).
        self.decide(middle, "mark").update(allocations=[])
        response = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        line = response.json()["lines"][0]
        locked = self.blob_at(line, BODIES[1][0])
        self.assertEqual((locked["role"], locked["decision_source"]), ("mark", "human"))
        # Still attached to a word, as any mark is — but claiming none of its PAWs.
        self.assertTrue(all(allocation["paws"] == 0 for allocation in locked["allocations"]))
        # Three words still need three bodies, and the dot is the only ink left.
        dot = self.blob_at(line, DOT[0])
        self.assertEqual(dot["role"], "body")
        self.assertIn("search-override", dot["attention"])
        self.assertTrue(response.json()["preview"])
        self.assertEqual(CalibrationReview.objects.get(mushaf=self.mushaf, page_number=1).revision, 1)

    def test_a_mark_that_still_claims_a_paw_is_refused(self):
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, BODIES[1][0]), "mark")
        response = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 422)

    def test_edges_sent_by_a_client_are_ignored_and_boxes_follow_the_ink(self):
        """No edge is placed by hand: a draft carries blob decisions, and every box is
        the extent of its word's ink — whatever a client sends beside them."""
        body = self.draft(self.doc)
        body["lines"][0]["words"] = [{"word_id": 2, "start_x": 900, "end_x": 450, "override": True, "shared": False}]
        for response in (
            self.client.post(self.url(1, "/preview"), body, content_type="application/json"),
            self.put(1, body),
        ):
            self.assertEqual(response.status_code, 200, response.content)
            words = response.json()["lines"][0]["words"]
            self.assertEqual([(w["start_x"], w["end_x"]) for w in words], [(right, left) for left, right in BODIES])
            self.assertNotIn("override", words[1])

    def test_a_box_follows_the_ink_given_to_its_word(self):
        body = self.draft(self.doc)
        # The second body handed to word 1: word 1 now reaches across it, and word 2,
        # left with no ink, keeps the edges it had.
        self.draft_blob(body, 0, BODIES[1][0]).update(allocations=[{"word_id": 1, "paws": 1}], ownership_explicit=True)
        words = self.put(1, body).json()["lines"][0]["words"]
        self.assertEqual((words[0]["start_x"], words[0]["end_x"]), (BODIES[0][1], BODIES[1][0]))
        self.assertEqual((words[1]["start_x"], words[1]["end_x"]), (BODIES[1][1], BODIES[1][0]))

    def test_accepting_a_preview_stores_what_it_showed(self):
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, BODIES[1][0]), "mark").update(allocations=[])
        shown = self.client.post(self.url(1, "/preview"), body, content_type="application/json").json()
        # A plain save stores the decisions but keeps the old reading's verdicts:
        # the dot is still the mark the first reading made it.
        saved = self.put(1, body).json()
        self.assertEqual(self.blob_at(saved["lines"][0], DOT[0])["role"], "mark")
        # Accepting re-reads under the same edits, and stores the preview itself.
        accepted = self.put(1, {**self.draft(saved), "realign": True})
        self.assertEqual(accepted.status_code, 200, accepted.content)
        stored, previewed = accepted.json()["lines"][0], shown["lines"][0]
        self.assertEqual(stored["words"], previewed["words"])
        self.assertEqual((stored["status"], stored["reason"]), (previewed["status"], previewed["reason"]))
        self.assertEqual(
            [(b["id"], b["role"], b["allocations"], b["attention"]) for b in stored["blobs"]],
            [(b["id"], b["role"], b["allocations"], b["attention"]) for b in previewed["blobs"]],
        )
        self.assertIn("search-override", self.blob_at(stored, DOT[0])["attention"])


class ConfirmTests(CalibrationApiTestCase):
    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def test_confirming_writes_the_words(self):
        response = self.confirm(1, self.draft(self.doc))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["confirmed_revision"], 2)
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        self.assertEqual(
            list(line.words.values_list("word_id", "start_x", "end_x")),
            [(word, right, left) for word, (left, right) in zip((1, 2, 3), BODIES, strict=True)],
        )
        approval = CalibrationRevision.objects.get(review__page_number=1, number=2)
        self.assertEqual(approval.kind, "confirmed")
        self.assertNotIn("context", approval.payload)

    def test_exceptions_must_be_acknowledged(self):
        body = self.draft(self.doc)
        body["lines"][0]["blobs"][0]["flag"] = "uncertain"
        self.assertEqual(self.confirm(1, body).status_code, 422)
        body["acknowledge_exceptions"] = True
        response = self.confirm(1, body)
        self.assertEqual(response.status_code, 200, response.content)
        approval = CalibrationRevision.objects.get(review__page_number=1, kind="confirmed")
        self.assertEqual([item["kind"] for item in approval.payload["acknowledged"]], ["flagged"])

    def test_a_count_that_does_not_close_is_an_exception(self):
        body = self.draft(self.doc)
        first = self.draft_blob(body, 0, BODIES[0][0])
        first["allocations"] = [{"word_id": 1, "paws": 2}]
        self.assertEqual(self.confirm(1, body).status_code, 422)


class SettingsTests(CalibrationApiTestCase):
    def test_a_save_checks_the_revision(self):
        url = f"/api/mushafs/{self.mushaf.id}/calibration/settings"
        data = {"revision": 0, "limit": 0.4}
        response = self.client.put(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.put(url, data, content_type="application/json").status_code, 409)

    def test_a_learned_draft_keeps_an_unlocked_baseline(self):
        self.process(1)
        doc = self.document(1)
        self.assertEqual(doc["library"]["mode"], "learned")
        stored = CalibrationRevision.objects.get(review__mushaf=self.mushaf, kind="processed")
        self.assertEqual(stored.payload["library"]["mode"], "shadow")
        self.assertEqual(stored.payload["library"]["pages"], [])
        library_row = FingerprintLibrary.objects.get(mushaf=self.mushaf)
        self.assertEqual((library_row.comparison, library_row.limit), ("descriptor32", 0.27))
        self.assertEqual(stored.payload["library"]["version"], library_row.version)

    def test_the_limit_is_saved_checked_and_the_set_is_grouped_with_it(self):
        url = f"/api/mushafs/{self.mushaf.id}/calibration/settings"
        data = {"revision": 0, "limit": 0.4}
        response = self.client.put(url, data, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        saved = response.json()
        self.assertEqual((saved["comparison"], saved["limit"], saved["default_limit"]), ("descriptor32", 0.4, 0.27))
        for refused in ({"limit": 0}, {"limit": -1}, {"limit": 11}, {"comparison": "unknown"}):
            body = {"revision": 1, **refused}
            self.assertEqual(self.client.put(url, body, content_type="application/json").status_code, 422)
        self.process(1)
        self.assertEqual(FingerprintLibrary.objects.get(mushaf=self.mushaf).limit, 0.4)
        self.assertEqual(self.document(1)["library"]["limit"], 0.4)
        # A null LIMIT is the comparison's default again.
        response = self.client.put(url, {"revision": 1, "limit": None}, content_type="application/json")
        self.assertEqual(response.json()["limit"], 0.27)
        self.assertEqual(response.json()["comparisons"], ["descriptor32", "descriptor32-size2"])
        # The size-weighted comparison is a choice like any other.
        body = {"revision": 2, "comparison": "descriptor32-size2", "limit": None}
        response = self.client.put(url, body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["comparison"], "descriptor32-size2")

    def test_a_confirmed_page_teaches_each_blob_under_what_it_holds(self):
        self.process(1)
        self.assertEqual(self.confirm(1, self.draft(self.document(1))).status_code, 200)
        samples = collect_library_examples(self.mushaf, find_confirmed_revisions(self.mushaf))
        self.assertTrue(samples)
        for sample in samples:
            self.assertEqual(find_role_of_key(parse_contents_key(sample["key"])), sample["role"])


class RestartTests(CalibrationApiTestCase):
    def test_restart_requires_apply_backs_up_and_starts_from_zero(self):
        self.process(1)
        self.assertEqual(self.confirm(1, self.draft(self.document(1))).status_code, 200)
        self.assertTrue(LineWord.objects.filter(line__page__mushaf=self.mushaf, line__page__page_number=1).exists())
        before = self.document(1)
        output = io.StringIO()
        call_command("restart_calibration", str(self.mushaf.pk), stdout=output)
        self.assertIn("DRY RUN", output.getvalue())
        self.assertEqual(self.document(1)["revision"], before["revision"])
        with TemporaryDirectory() as directory:
            backup = Path(directory) / "backup.zip"
            call_command("restart_calibration", str(self.mushaf.pk), apply=True, backup=backup, stdout=io.StringIO())
            self.assertTrue(backup.is_file())
        # A real zero: no review, no revision, no fingerprint set; the snapshots stay.
        self.assertFalse(CalibrationReview.objects.filter(mushaf=self.mushaf).exists())
        self.assertFalse(CalibrationRevision.objects.filter(review__mushaf=self.mushaf).exists())
        self.assertFalse(FingerprintLibrary.objects.filter(mushaf=self.mushaf).exists())
        self.assertTrue(CalibrationSnapshot.objects.filter(mushaf=self.mushaf).exists())
        self.assertEqual(find_confirmed_revisions(self.mushaf), [])
        self.assertFalse(self.document(1)["processed"])
        # Words exist only by confirmation: a restarted page has none.
        self.assertFalse(LineWord.objects.filter(line__page__mushaf=self.mushaf, line__page__page_number=1).exists())


class LearningTests(CalibrationApiTestCase):
    """Page 1 confirmed, page 2 read with it."""

    def setUp(self):
        super().setUp()
        self.process(1)
        self.confirm(1, self.draft(self.document(1)))
        self.process(2)

    def test_the_next_page_is_predicted_from_the_confirmed_one(self):
        document = self.document(2)
        self.assertEqual(document["library"]["pages"], [1])
        self.assertFalse(document["library"]["hid_own_page"])
        # 3 bodies + 1 dot, twice, all printed alike: a copy of a fingerprint is not kept.
        self.assertGreater(document["library"]["examples"], 0)
        self.assertLessEqual(document["library"]["fingerprints"], document["library"]["examples"])
        library_row = FingerprintLibrary.objects.get(mushaf=self.mushaf)
        self.assertEqual(document["library"]["version"], library_row.version)
        # The library answers once it knows letters and marks, and says how sure.
        blob = self.blob_at(document["lines"][0], BODIES[0][0])
        self.assertEqual(blob["proposed_role"], "body")
        self.assertEqual(blob["proposal"]["reasons"], [])
        self.assertGreater(blob["proposal"]["confidence"], 0.5)

    def test_the_evaluation_lays_three_results_against_the_confirmation(self):
        response = self.client.get(f"/api/mushafs/{self.mushaf.id}/calibration/evaluation")
        self.assertEqual(response.status_code, 200, response.content)
        report = response.json()
        self.assertEqual((report["confirmed_pages"], report["activation_allowed"]), (1, False))
        page = report["pages"][0]
        self.assertEqual(set(page["results"]), {"frozen", "canonical", "calibrated"})
        self.assertEqual(page["results"]["canonical"], {"body_as_mark": 0, "mark_as_body": 0, **NO_WORD_ERRORS})
        self.assertEqual(page["results"]["frozen"], NO_WORD_ERRORS)

    def test_visual_comparison_uses_retained_snapshots_and_confirmed_not_draft_edges(self):
        original = self.document(1)
        body = self.draft(original)
        # After confirming, the second body is given to word 1 in the draft: its box
        # now reaches across it, but the confirmed reading's does not.
        middle = self.blob_at(original["lines"][0], BODIES[1][0])["id"]
        next(blob for blob in body["lines"][0]["blobs"] if blob["id"] == middle).update(
            allocations=[{"word_id": 1, "paws": 1}], ownership_explicit=True
        )
        self.assertEqual(self.put(1, body).status_code, 200)
        with mock.patch("api.services.line_images.render_mushaf_page", side_effect=AssertionError("no PDF rendering")):
            response = self.client.get(self.url(1, "/evaluation"))
        self.assertEqual(response.status_code, 200, response.content)
        row = response.json()["lines"][0]
        self.assertIn("/calibration/", row["image_url"])
        self.assertEqual(set(row["readings"]), {"frozen", "canonical", "calibrated", "confirmed"})
        self.assertEqual(row["readings"]["confirmed"]["words"][0]["end_x"], BODIES[0][0])
        self.assertEqual(self.document(1)["lines"][0]["words"][0]["end_x"], BODIES[1][0])

    def test_visual_comparison_requires_confirmation(self):
        self.assertEqual(self.client.get(self.url(2, "/evaluation")).status_code, 404)

    def test_page_states_list_both_pages(self):
        response = self.client.get(f"/api/mushafs/{self.mushaf.id}/calibration/pages")
        states = {row["page"]: row for row in response.json()["pages"]}
        self.assertEqual(states[1]["confirmed_revision"], 2)
        self.assertIsNone(states[2]["confirmed_revision"])
        self.assertTrue(states[2]["processed"])


class SurvivalTests(CalibrationApiTestCase):
    def test_reprocessing_detection_keeps_snapshots_reviews_and_history(self):
        self.process(1)
        self.confirm(1, self.draft(self.document(1)))
        Page.objects.get(mushaf=self.mushaf, page_number=1).lines.all().delete()
        self.assertEqual(CalibrationSnapshot.objects.filter(mushaf=self.mushaf, page_number=1).count(), 2)
        review = CalibrationReview.objects.get(mushaf=self.mushaf, page_number=1)
        self.assertEqual(review.confirmed_revision, 2)
        self.assertFalse(LineWord.objects.filter(line__page__page_number=1).exists())
        self.assertTrue(self.document(1)["stale"])


class FusionTestCase(CalibrationApiTestCase):
    """Page 1's first line prints words 2 and 3 as one blob."""

    def setUp(self):
        super().setUp()
        with drawn_pages(fused_page=1):
            self.client.post(self.url(1, "/process"))
        self.doc = self.document(1)

    def share(self, body: dict, words: list[int]) -> dict:
        blob = self.decide(self.draft_blob(body, 0, FUSED[0]), "body")
        blob.update(ownership_explicit=True, allocations=[{"word_id": word, "paws": 1} for word in words])
        return body


class FusionTests(FusionTestCase):
    def test_a_word_whose_only_ink_is_a_shared_blob_is_placed(self):
        body = self.share(self.draft(self.doc), [2, 3])
        response = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        line = response.json()["lines"][0]
        self.assertEqual(line["status"], "exact")
        words = {word["word_id"]: word for word in line["words"]}
        self.assertEqual(sorted(words), [1, 2, 3])
        # Each starts or ends at the middle of the blob they share, until dragged.
        middle = (FUSED[0] + FUSED[1]) // 2
        self.assertEqual((words[2]["start_x"], words[2]["end_x"]), (FUSED[1], middle))
        self.assertEqual((words[3]["start_x"], words[3]["end_x"]), (middle, FUSED[0]))
        self.assertTrue(words[2]["shared"] and words[3]["shared"])
        self.assertEqual((words[1]["start_x"], words[1]["end_x"]), BODIES[0][::-1])
        self.assertEqual(self.blob_at(line, DOT[0])["role"], "mark")
        # Every count closes on its own share: nothing to acknowledge.
        self.assertEqual(calibration_service.exceptions(response.json()), [])

    def test_a_blob_can_only_be_shared_by_neighbouring_words(self):
        body = self.share(self.draft(self.doc), [1, 3])
        response = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 422)


#: A knife line straight down through the fused blob at page x 470, top to bottom of
#: the line: word 2 keeps x 470-489, word 3 the rest — far from the middle (415).
KNIFE = [470, LINE_TOPS[0] + 2, 470, LINE_TOPS[0] + 38]


class KnifeTests(FusionTestCase):
    """Page 1's fused blob, shared by words 2 and 3, cut by hand."""

    def cut(self, body: dict, lines: list[list[int]], owners: list[int]) -> dict:
        self.draft_blob(body, 0, FUSED[0])["cut"] = {"lines": lines, "owners": owners}
        return body

    def save_cut(self, lines: list[list[int]], owners: list[int]):
        """Share the blob by words 2 and 3, cut it, and accept the reading — so word 3,
        whose only ink is that blob, is on the line to take its edges."""
        body = self.cut(self.share(self.draft(self.doc), [2, 3]), lines, owners)
        with drawn_pages(fused_page=1):
            return self.put(1, {**body, "realign": True})

    def words_of(self, document: dict) -> dict[int, dict]:
        return {word["word_id"]: word for word in document["lines"][0]["words"]}

    def test_a_cut_gives_each_word_the_extent_of_its_own_piece(self):
        saved = self.save_cut([KNIFE], [2, 3])
        self.assertEqual(saved.status_code, 200, saved.content)
        words = self.words_of(saved.json())
        self.assertEqual((words[2]["start_x"], words[2]["end_x"]), (FUSED[1], 470))
        self.assertEqual((words[3]["start_x"], words[3]["end_x"]), (470, FUSED[0]))
        self.assertTrue(words[2]["shared"] and words[3]["shared"])
        cut = self.blob_at(saved.json()["lines"][0], FUSED[0])["cut"]
        self.assertEqual(cut["owners"], [2, 3])
        # Measured by the server, rightmost piece first; the line's pixels went back.
        top = LINE_TOPS[0] + 8
        self.assertEqual(
            cut["pieces"],
            [
                {"x": 470, "y": top, "w": FUSED[1] - 470, "h": 24, "area": (FUSED[1] - 470) * 24},
                {"x": FUSED[0], "y": top, "w": 470 - FUSED[0], "h": 24, "area": (470 - FUSED[0]) * 24},
            ],
        )

    def test_the_pieces_follow_the_owners_order(self):
        words = self.words_of(self.save_cut([KNIFE], [3, 2]).json())
        self.assertEqual((words[3]["start_x"], words[3]["end_x"]), (FUSED[1], 470))
        self.assertEqual((words[2]["start_x"], words[2]["end_x"]), (470, FUSED[0]))

    def test_a_cut_that_does_not_give_each_word_one_piece_is_refused(self):
        top = LINE_TOPS[0]
        # A line that grazes the top of the blob cuts nothing off.
        grazing = self.cut(self.share(self.draft(self.doc), [2, 3]), [[400, top + 2, 402, top + 9]], [2, 3])
        self.assertEqual(self.put(1, grazing).status_code, 422)
        # Owners that are not the blob's words.
        strangers = self.cut(self.share(self.draft(self.doc), [2, 3]), [KNIFE], [2, 4])
        self.assertEqual(self.put(1, strangers).status_code, 422)
        # A line off the line's box.
        off = self.cut(self.share(self.draft(self.doc), [2, 3]), [[470, top - 30, 470, top + 38]], [2, 3])
        self.assertEqual(self.put(1, off).status_code, 422)
        # A blob only one word holds is not cut.
        alone = self.cut(self.share(self.draft(self.doc), [2]), [KNIFE], [2, 3])
        self.assertEqual(self.put(1, alone).status_code, 422)

    def test_unsharing_the_blob_drops_its_cut(self):
        saved = self.save_cut([KNIFE], [2, 3]).json()
        self.assertIn("cut", self.blob_at(saved["lines"][0], FUSED[0]))
        body = self.draft(saved)
        self.draft_blob(body, 0, FUSED[0]).update(allocations=[{"word_id": 2, "paws": 2}])
        again = self.put(1, body).json()
        self.assertNotIn("cut", self.blob_at(again["lines"][0], FUSED[0]))

    def test_a_save_that_sends_no_cut_takes_it_off(self):
        saved = self.save_cut([KNIFE], [2, 3]).json()
        again = self.put(1, self.share(self.draft(saved), [2, 3])).json()
        self.assertNotIn("cut", self.blob_at(again["lines"][0], FUSED[0]))
        words = self.words_of(again)
        middle = (FUSED[0] + FUSED[1]) // 2
        self.assertEqual((words[2]["end_x"], words[3]["start_x"]), (middle, middle))

    def test_processing_the_page_again_keeps_the_cut(self):
        saved = self.save_cut([KNIFE], [2, 3]).json()
        with drawn_pages(fused_page=1):
            calibration_service.make_fresh_draft_of_page(
                self.mushaf, 1, expected_revision=saved["revision"], user=default_user()
            )
        document = self.document(1)
        self.assertEqual(self.blob_at(document["lines"][0], FUSED[0])["cut"]["lines"], [KNIFE])
        words = self.words_of(document)
        self.assertEqual((words[2]["end_x"], words[3]["start_x"]), (470, 470))

    def test_confirming_writes_the_cut_words(self):
        saved = self.save_cut([KNIFE], [2, 3]).json()
        body = self.cut(self.share(self.draft(saved), [2, 3]), [KNIFE], [2, 3])
        confirmed = self.confirm(1, {**body, "acknowledge_exceptions": True})
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        stored = {
            word.word_id: (word.start_x, word.end_x)
            for word in LineWord.objects.filter(line__page__page_number=1, line__line_number=1)
        }
        self.assertEqual((stored[2], stored[3]), ((FUSED[1], 470), (470, FUSED[0])))


class FusedUnitTests(SimpleTestCase):
    def test_chains_join_and_only_neighbours_in_one_aya_do(self):
        stream = [{"id": ident, "aya": "2:5" if ident < 7 else "2:6"} for ident in range(1, 10)]

        def shared(*ids: int) -> dict:
            return {"role": "body", "ownership_explicit": True, "allocations": [{"word_id": i, "paws": 1} for i in ids]}

        units = calibration_service._fused_units
        # Blobs shared by 4-5 and by 5-6 chain into one unit of three words.
        self.assertEqual(units([{"blobs": [shared(4, 5), shared(5, 6)]}], stream), {4: [4, 5, 6]})
        # One blob cannot join words with another word between them...
        self.assertEqual(units([{"blobs": [shared(1, 3)]}], stream), {})
        # ...nor two ayat — and a chain that would is refused whole.
        self.assertEqual(units([{"blobs": [shared(5, 6), shared(6, 7)]}], stream), {})


class EvaluationCountTests(SimpleTestCase):
    def test_wrong_lines_extras_and_duplicates_are_counted(self):
        truth = {1: [((1, 1), 610, 580)], 2: [((1, 1), 490, 460)], 3: [((1, 1), 370, 340)]}
        found = {
            1: [((1, 2), 610, 580)],  # the right x on the wrong line
            2: [((1, 1), 490, 460), ((1, 2), 490, 460)],  # placed twice
            3: [((1, 1), 380, 340)],  # moved
            9: [((1, 1), 300, 250)],  # a word the page does not have
            10: [((2, 1), 300, 250)],  # the next page's word: none of this page's business
        }
        self.assertEqual(
            calibration_service._word_errors(found, truth, 1),
            {"words_moved": 1, "words_wrong_line": 1, "words_missing": 0, "words_duplicated": 1, "words_extra": 1},
        )


class ReprocessTests(CalibrationApiTestCase):
    def test_processing_again_keeps_the_decisions_on_unchanged_lines(self):
        self.process(1)
        self.doc = self.document(1)
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark", marks=["ijamDot"])
        self.assertEqual(self.put(1, body).status_code, 200)
        # Line 2 is re-reviewed: its snapshot, and so the page, goes stale.
        Segment.objects.filter(line__page__page_number=1, line__line_number=2).update(bbox_w=700 - RING[0] - 1)
        self.assertTrue(self.document(1)["stale"])
        self.assertEqual(self.process(1).status_code, 202)
        fresh = self.document(1)
        self.assertFalse(fresh["stale"])
        dot = self.blob_at(fresh["lines"][0], DOT[0])
        self.assertEqual((dot["decided"], dot["decision_source"]), ({"paws": [], "marks": ["ijamDot"]}, "human"))
        # The boxes are the new reading's, from the ink.
        words = fresh["lines"][0]["words"]
        self.assertEqual([(w["start_x"], w["end_x"]) for w in words], [(right, left) for left, right in BODIES])
        # ... and the new prediction record carries none of it.
        predicted = (
            CalibrationRevision.objects.filter(review__page_number=1, kind="processed").order_by("number").last()
        )
        assert predicted is not None
        self.assertFalse(any(blob.get("decided") for blob in predicted.payload["lines"][0]["blobs"]))


class CrossingTestCase(CalibrationApiTestCase):
    """Aya 6 runs from page 1's second line onto page 2's first: page 1's context."""

    def setUp(self):
        super().setUp()
        kufi = CountingSystem.objects.get(name="Kufi")
        Aya.objects.filter(counting_system=kufi, sura_id=2, number__in=(7, 8)).delete()
        Aya.objects.create(counting_system=kufi, sura_id=2, number=7, start_word_id=10)
        segments = Segment.objects.filter(line__page__mushaf=self.mushaf)
        segments.filter(line__page__page_number=1, line__line_number=2).update(has_separator=False)
        segments.filter(line__page__page_number=2, line__line_number=1).update(aya_number=6)
        segments.filter(line__page__page_number=2, line__line_number=2).update(aya_number=7)

    def process(self, page: int):
        with drawn_pages(ringless={1: (2,)}):
            return self.client.post(self.url(page, "/process"))


class ContextTests(CrossingTestCase):
    def test_a_changed_neighbour_stops_reading_until_the_page_is_processed_again(self):
        self.assertEqual(self.process(1).status_code, 202)
        self.doc = self.document(1)
        self.assertEqual([(row["page_number"], row["line_number"]) for row in self.doc["context"]], [(2, 1)])
        self.assertEqual([row["status"] for row in self.doc["lines"]], ["exact", "exact"])
        body = self.draft(self.doc)
        self.decide(self.draft_blob(body, 0, DOT[0]), "mark")
        self.assertEqual(self.put(1, body).status_code, 200)
        # The neighbouring line is re-reviewed.
        Segment.objects.filter(line__page__page_number=2, line__line_number=1).update(bbox_w=700 - RING[0] - 1)
        document = self.document(1)
        self.assertEqual((document["stale"], document["context_stale"]), (False, True))
        preview = self.client.post(self.url(1, "/preview"), self.draft(document), content_type="application/json")
        self.assertEqual(preview.status_code, 409)
        # Saving reads nothing, so it still works; processing again is now allowed,
        # and keeps the decision made on the unchanged line.
        self.assertEqual(self.put(1, self.draft(document)).status_code, 200)
        self.assertEqual(self.process(1).status_code, 202)
        fresh = self.document(1)
        self.assertFalse(fresh["context_stale"])
        self.assertTrue(self.blob_at(fresh["lines"][0], DOT[0])["decided"])

    def test_changed_confirmed_labels_in_context_require_reprocessing(self):
        self.process(2)
        self.confirm(2, self.draft(self.document(2), acknowledge_exceptions=True))
        self.process(1)
        before = self.document(1)
        self.assertFalse(before["context_stale"])
        self.doc = self.document(2)
        body = self.draft(self.doc, acknowledge_exceptions=True)
        self.decide(self.draft_blob(body, 0, DOT[0]), "body")
        self.assertEqual(self.confirm(2, body).status_code, 200)
        after = self.document(1)
        self.assertTrue(after["context_stale"])
        self.assertEqual(
            self.client.post(self.url(1, "/preview"), self.draft(after), content_type="application/json").status_code,
            409,
        )
        self.process(1)
        self.assertFalse(self.document(1)["context_stale"])


class CopyTests(CalibrationApiTestCase):
    """A page processed and confirmed, then carried into another mushaf."""

    def setUp(self):
        super().setUp()
        self.process(1)
        self.confirm(1, self.draft(self.document(1)))

    def test_a_duplicate_keeps_its_reviews_current(self):
        copy = cloning.duplicate(self.mushaf, owner=self.mushaf.owner)
        document = self.client.get(f"/api/mushafs/{copy.id}/pages/1/calibration").json()
        self.assertFalse(document["stale"])
        own = str(Line.objects.get(page__mushaf=copy, page__page_number=1, line_number=1).pk)
        original = str(Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1).pk)
        self.assertEqual((document["lines"][0]["line_id"], document["lines"][0]["source_line_id"]), (own, original))
        report = self.client.get(f"/api/mushafs/{copy.id}/calibration/evaluation").json()
        self.assertEqual(report["confirmed_pages"], 1)

    def test_importing_over_a_worked_mushaf_shifts_every_revision_reference(self):
        CalibrationSettings.objects.create(mushaf=self.mushaf, revision=3)
        _, output = bundle.build_mushaf_bundle(self.mushaf.pk, user=self.mushaf.owner)
        with output:
            data = output.read()
        bundle.apply_bundle(self.mushaf.pk, SimpleUploadedFile("work.zip", data), user=self.mushaf.owner, replace=True)
        review = CalibrationReview.objects.get(mushaf=self.mushaf, page_number=1)
        # The imported processing and confirmation follow the history they joined,
        # and the page and its approval still name the processing they came from.
        assert review.confirmed_revision is not None
        processed = review.confirmed_revision - 1
        self.assertGreater(processed, 2)
        self.assertEqual(review.payload["processed_revision"], processed)
        approval = review.revisions.get(number=review.confirmed_revision)
        self.assertEqual(approval.payload["processed_revision"], processed)
        self.assertEqual(review.revisions.get(number=processed).kind, "processed")
        self.assertFalse(self.document(1)["stale"])
        setting = CalibrationSettings.objects.get(mushaf=self.mushaf)
        self.assertEqual(setting.revision, 3)


class MarkEdgeTests(CalibrationApiTestCase):
    """Page 1's first line carries a stray mark just left of its first body."""

    def test_a_word_spans_its_marks_as_well_as_its_bodies(self):
        with drawn_pages(stray=True):
            self.assertEqual(self.client.post(self.url(1, "/process")).status_code, 202)
        line = self.document(1)["lines"][0]
        stray = self.blob_at(line, STRAY[0])
        self.assertEqual((stray["role"], stray["allocations"]), ("mark", [{"word_id": 1, "paws": 0}]))
        first = line["words"][0]
        # Its body alone would end the word at 580; the mark carries it on to 560.
        self.assertEqual((first["word_id"], first["start_x"], first["end_x"]), (1, BODIES[0][1], STRAY[0]))

    def process_stray(self) -> None:
        with drawn_pages(stray=True):
            self.assertEqual(self.client.post(self.url(1, "/process")).status_code, 202)
        self.doc = self.document(1)

    def test_a_mark_given_to_another_word_moves_both_boxes(self):
        self.process_stray()
        body = self.draft(self.doc)
        self.draft_blob(body, 0, STRAY[0]).update(allocations=[{"word_id": 2, "paws": 0}], ownership_explicit=True)
        response = self.put(1, body)
        self.assertEqual(response.status_code, 200, response.content)
        words = response.json()["lines"][0]["words"]
        self.assertEqual((words[0]["start_x"], words[0]["end_x"]), (BODIES[0][1], BODIES[0][0]))
        self.assertEqual((words[1]["start_x"], words[1]["end_x"]), (STRAY[1], BODIES[1][0]))

    def test_sending_back_the_draft_as_it_stands_is_no_edit(self):
        self.process_stray()
        self.assertEqual(self.put(1, self.draft(self.doc)).status_code, 200)
        review = CalibrationReview.objects.get(mushaf=self.mushaf, page_number=1)
        self.assertEqual(review.payload["pending_ayas"], [])
        self.assertEqual([row["words"] for row in review.payload["lines"]], [row["words"] for row in self.doc["lines"]])


class DecisionTests(CalibrationApiTestCase):
    def setUp(self):
        super().setUp()
        self.process(1)
        self.doc = self.document(1)

    def test_owners_sent_without_a_decision_are_no_lock(self):
        # What undoing an accepted preview sends: the reading from before it, with
        # nobody's decision on it. Stored as a reading, never as a hard lock.
        body = self.draft(self.doc)
        self.draft_blob(body, 0, DOT[0]).update(decided=None, allocations=[{"word_id": 1, "paws": 0}])
        stored = self.blob_at(self.put(1, body).json()["lines"][0], DOT[0])
        self.assertIsNone(stored["decided"])
        self.assertNotEqual(stored["decision_source"], "human")

    def test_letters_that_are_not_the_words_pieces_are_refused(self):
        body = self.draft(self.doc)
        first = self.draft_blob(body, 0, BODIES[0][0])
        self.decide(first, "body", letters=["ظظظ"])
        self.assertEqual(self.put(1, body).status_code, 422)


class ScopedPreviewTests(CrossingTestCase):
    """A preview reads the page whole but takes the new reading only for what was
    edited. These pin the two ways that could lose or double a word: a word the
    reading moves to another line, and a line that gains a word of the edited aya.
    """

    def edited_aya_6(self) -> dict:
        self.assertEqual(self.process(1).status_code, 202)
        self.doc = self.document(1)
        body = self.draft(self.doc)
        # A decision on one of line 2's bodies puts aya 6 — and only aya 6 — in play.
        self.decide(self.draft_blob(body, 1, BODIES[1][0]), "body")
        return body

    def preview_with(self, move) -> dict:
        from dataclasses import replace

        from core.word_boundary.engine import detect_prepared

        def moved(*args, **kwargs):
            result = detect_prepared(*args, **kwargs)
            words = [list(line.words) for line in result.lines]
            move(words)
            return replace(
                result, lines=[replace(line, words=placed) for line, placed in zip(result.lines, words, strict=True)]
            )

        body = self.edited_aya_6()
        with mock.patch.object(calibration_service, "detect_prepared", side_effect=moved):
            response = self.client.post(self.url(1, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @staticmethod
    def ids(row: dict) -> list[int]:
        return [word["word_id"] for word in row["words"] if word["word_id"] is not None]

    def test_a_word_moved_to_the_next_line_is_there_once(self):
        def move(words):  # word 6 leaves page 1's second line for page 2's first
            box = words[1].pop()
            words[2].insert(0, replace_components(box))

        shown = self.preview_with(move)
        everywhere = [ident for row in shown["lines"] + shown["context"] for ident in self.ids(row)]
        self.assertEqual(everywhere.count(6), 1)
        self.assertNotIn(6, self.ids(shown["lines"][1]))

    def test_a_word_moved_onto_a_line_of_another_aya_lands_there(self):
        def move(words):  # word 4 leaves the second line for the first, which holds only aya 5
            box = words[1].pop(0)
            words[0].append(replace_components(box))

        shown = self.preview_with(move)
        self.assertEqual(self.ids(shown["lines"][0]), [1, 2, 3, 4])
        self.assertNotIn(4, self.ids(shown["lines"][1]))


def replace_components(box):
    """A word box moved to another line takes none of that line's ink with it."""
    from dataclasses import replace

    return replace(box, components=[])


class ChangedAyaTests(SimpleTestCase):
    def test_ink_passed_between_ayat_brings_the_other_aya_in(self):
        original = {1: {"aya": "2:5"}, 4: {"aya": "2:6"}, 10: {"aya": "2:7"}, 11: {"aya": "2:8"}}

        def blob(ident: int, owner: int) -> dict:
            return {"id": ident, "allocations": [{"word_id": owner, "paws": 1}]}

        before = {"blobs": [blob(1, 1), blob(2, 10)]}
        after = {"blobs": [blob(1, 4), blob(2, 11)]}
        # Blob 1 passes from aya 5 to the edited aya 6, so aya 5 changed too; blob 2
        # passes between two ayat nobody edited, and brings neither in.
        scope = calibration_service._changed_ayas([(before, after, None)], {"2:6"}, original)
        self.assertEqual(scope, {"2:5", "2:6"})


class PageLearningTests(CalibrationApiTestCase):
    """Every line's dot is the same drawn glyph, so one decided dot names them all. The
    mushaf is read for its letters alone (not Hafs), so only the shapes type a mark."""

    def setUp(self):
        super().setUp()
        letters_alone = mock.patch.object(calibration_service, "does_mushaf_follow_the_text", return_value=False)
        letters_alone.start()
        self.addCleanup(letters_alone.stop)

    def type_dots(self, body: dict, lines: tuple[int, ...]) -> dict:
        for index in lines:
            self.decide(self.draft_blob(body, index, DOT[0]), "mark", marks=["ijamDot"])
        return body

    def dot_reading(self, document: dict, index: int) -> dict | None:
        return self.blob_at(document["lines"][index], DOT[0])["reading"]

    def test_a_type_confirmed_on_one_page_is_read_on_the_next(self):
        self.process(1)
        self.doc = self.document(1)
        self.assertEqual(self.confirm(1, self.type_dots(self.draft(self.doc), (0, 1))).status_code, 200)
        self.process(2)
        document = self.document(2)
        for index in (0, 1):
            self.assertEqual(self.dot_reading(document, index), {"paws": [], "marks": ["ijamDot"]})

    def test_saving_teaches_nothing_and_a_realign_teaches_the_page(self):
        self.process(1)
        self.doc = self.document(1)
        before = self.dot_reading(self.doc, 1)
        self.assertNotEqual(before, {"paws": [], "marks": ["ijamDot"]})
        saved = self.put(1, self.type_dots(self.draft(self.doc), (0,))).json()
        self.assertEqual(self.dot_reading(saved, 1), before)
        realigned = self.put(1, {**self.type_dots(self.draft(saved), (0,)), "realign": True})
        self.assertEqual(realigned.status_code, 200, realigned.content)
        self.assertEqual(self.dot_reading(realigned.json(), 1), {"paws": [], "marks": ["ijamDot"]})


class TypeDoubtTests(CalibrationApiTestCase):
    """Every line carries a dot and a flat bar: two mark shapes. Page 1 is confirmed
    with the dots typed ijamDot and the bars fatha; page 2 is processed and open."""

    def setUp(self):
        super().setUp()
        with drawn_pages(bar=True):
            self.client.post(self.url(1, "/process"))
        self.doc = self.document(1)
        body = self.draft(self.doc)
        for index in (0, 1):
            self.type_mark(body, index, DOT[0], "ijamDot")
            self.type_mark(body, index, BAR[0], "fatha")
        self.assertEqual(self.confirm(1, body).status_code, 200)
        with drawn_pages(bar=True):
            self.client.post(self.url(2, "/process"))
        self.doc = self.document(2)

    def type_mark(self, body: dict, index: int, left: int, kind: str) -> dict:
        blob = self.decide(self.draft_blob(body, index, left), "mark", marks=[kind])
        blob["allocations"] = [{**allocation, "paws": 0} for allocation in blob["allocations"]]
        return blob

    def test_a_type_the_other_pages_disagree_with_is_doubted(self):
        body = self.draft(self.doc)
        slip = self.type_mark(body, 0, BAR[0], "ijamDot")
        self.type_mark(body, 0, DOT[0], "ijamDot")
        response = self.client.post(self.url(2, "/preview"), body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        line = response.json()["lines"][0]
        doubts = [(blob["id"], blob["doubt"]) for blob in line["blobs"] if blob.get("doubt")]
        self.assertEqual(doubts, [(slip["id"], "fatha")])


class EraseTests(CalibrationApiTestCase):
    """The stray speck by word 1, erased: noise the line's cutting left, not ink of
    the text — read around, kept through processing, cut out of the line's PNG."""

    def setUp(self):
        super().setUp()
        # Line images at the page's own resolution, so the page's pixels index them.
        self.mushaf.line_png_dpi = LinePngDpiChoices.DPI_300
        self.mushaf.save(update_fields=["line_png_dpi"])
        with drawn_pages(stray=True):
            self.client.post(self.url(1, "/process"))
        self.doc = self.document(1)

    def erase(self, document: dict, erased: bool = True) -> dict:
        body = self.draft(document, realign=True)
        self.draft_blob(body, 0, STRAY[0])["erased"] = erased
        response = self.put(1, body)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def exported_alpha(self) -> tuple[np.ndarray, tuple[int, int]]:
        picture = io.BytesIO()
        _drawn_page(stray=True).save(picture, format="PNG")
        with mock.patch.object(pdf, "render_page", return_value=picture.getvalue()):
            export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        with line.line_png.open("rb") as handle:
            alpha = np.asarray(Image.open(handle).convert("RGBA").getchannel("A"))
        return alpha, export.find_line_image_origin(line, coordinates.page_column(line.page))

    def png_state(self) -> dict:
        page = Page.objects.get(mushaf=self.mushaf, page_number=1)
        context = data_export.load_export_context(self.mushaf, read_export_settings_of_mushaf(self.mushaf))
        document, _ = data_export.build_page_and_files(context, page, images=False, maps=False)
        return document["lines"][0]

    def test_erased_ink_belongs_to_no_word_and_the_word_reads_without_it(self):
        line = self.doc["lines"][0]
        # Read at first as word 1's mark, so word 1's box reaches out to hold it.
        self.assertTrue(self.blob_at(line, STRAY[0])["allocations"])
        self.assertEqual(line["words"][0]["end_x"], STRAY[0])
        line = self.erase(self.doc)["lines"][0]
        stray = self.blob_at(line, STRAY[0])
        self.assertEqual((stray["erased"], stray["allocations"], stray["attention"]), (True, [], []))
        self.assertEqual(line["words"][0]["end_x"], BODIES[0][0])

    def test_an_erase_holds_when_the_page_is_processed_again(self):
        saved = self.erase(self.doc)
        with drawn_pages(stray=True):
            calibration_service.make_fresh_draft_of_page(
                self.mushaf, 1, expected_revision=saved["revision"], user=default_user()
            )
        line = self.document(1)["lines"][0]
        self.assertEqual(self.blob_at(line, STRAY[0])["erased"], True)
        self.assertEqual(line["words"][0]["end_x"], BODIES[0][0])

    def test_an_ornament_is_not_erased(self):
        body = self.draft(self.doc)
        self.ornament_of(self.doc, body)["erased"] = True
        self.assertEqual(self.put(1, body).status_code, 422)

    def test_the_line_image_is_exported_without_it(self):
        self.erase(self.doc)
        alpha, (left, top) = self.exported_alpha()
        middle = LINE_TOPS[0] + 2 - top
        self.assertEqual(alpha[middle, STRAY[0] + 2 - left], 0)
        self.assertGreater(alpha[middle, DOT[0] + 2 - left], 0)

    def test_the_data_export_says_a_png_was_cut_with_other_erases(self):
        saved = self.erase(self.doc)
        self.exported_alpha()
        line = self.png_state()
        self.assertFalse(line["png"]["outdated"])
        self.assertTrue(next(blob for blob in line["blobs"] if blob["box"]["page"][0] == STRAY[0])["erased"])
        self.erase(saved, erased=False)
        self.assertTrue(self.png_state()["png"]["outdated"])
