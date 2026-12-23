"""The landing page's sample: a random finished page of a published mushaf.

Built on the drawn pages of ``test_calibration_api`` (through ``test_data_export``):
page 1 is processed in Ink and approved, its lines exported and checked, its mushaf
published — finished. Page 2 is never approved, so it is never the sample.
"""

from django.core.cache import cache
from django.db.models import F
from django.test import Client

from api.models import CalibrationReview, Line, Mushaf, Page, VisibilityChoices
from api.services.exports import export_page
from api.tests.helpers import default_user
from api.tests.test_data_export import ExportTestCase

SAMPLE_URL = "/api/gallery/sample-page"


class SamplePageTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.visitor = Client()

    def finish_page_one(self) -> None:
        self.confirm_typed()
        export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        Page.objects.filter(mushaf=self.mushaf, page_number=1).update(lines_finalized=True)
        Mushaf.objects.filter(pk=self.mushaf.pk).update(visibility=VisibilityChoices.PUBLISHED)

    def ask_for_sample(self):
        # The list of finished pages is cached; each question here is about now.
        cache.clear()
        return self.visitor.get(SAMPLE_URL)

    def assert_no_sample(self) -> None:
        self.assertEqual(self.ask_for_sample().status_code, 204)

    def test_with_no_finished_page_there_is_no_sample(self):
        self.assert_no_sample()

    def test_a_finished_page_is_the_sample_with_its_approved_ink(self):
        self.finish_page_one()
        response = self.ask_for_sample()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "public, max-age=60")
        sample = response.json()
        self.assertEqual((sample["mushaf"]["id"], sample["mushaf"]["name"]), (str(self.mushaf.id), "Calibration"))
        self.assertEqual((sample["page_number"], sample["page"]["page"]), (1, 1))
        self.assertEqual(sorted(sample["line_images"]), ["1", "2"])
        self.assertEqual([aya["aya"] for aya in sample["ayat"]], [5, 6])

        ink = sample["calibration"]
        self.assertEqual(ink["confirmed_revision"], ink["revision"])
        self.assertEqual((ink["processed"], ink["stale"]), (True, False))
        self.assertEqual([line["line_number"] for line in ink["lines"]], [1, 2])
        self.assertTrue(all(line["labels_url"] for line in ink["lines"]))
        # The editor's working state stays behind.
        self.assertFalse({"settings", "stream", "library"} & set(ink))
        self.assertEqual((ink["context"], ink["issues"]), ([], []))

    def test_an_unpublished_mushaf_is_never_the_sample(self):
        self.finish_page_one()
        Mushaf.objects.filter(pk=self.mushaf.pk).update(visibility=VisibilityChoices.PRIVATE)
        self.assert_no_sample()

    def test_a_page_whose_lines_were_not_checked_is_left_out(self):
        self.finish_page_one()
        Page.objects.filter(mushaf=self.mushaf, page_number=1).update(lines_finalized=False)
        self.assert_no_sample()

    def test_a_page_whose_ayat_were_not_reviewed_is_left_out(self):
        self.finish_page_one()
        Page.objects.filter(mushaf=self.mushaf, page_number=1).update(reviewed=False)
        self.assert_no_sample()

    def test_a_page_with_a_line_never_exported_is_left_out(self):
        self.finish_page_one()
        Line.objects.filter(page__mushaf=self.mushaf, page__page_number=1, line_number=2).update(line_png="")
        self.assert_no_sample()

    def test_ink_changed_after_its_approval_is_left_out(self):
        self.finish_page_one()
        CalibrationReview.objects.filter(mushaf=self.mushaf, page_number=1).update(revision=F("revision") + 1)
        self.assert_no_sample()

    def test_a_page_whose_lines_moved_after_ink_is_left_out(self):
        self.finish_page_one()
        Line.objects.filter(page__mushaf=self.mushaf, page__page_number=1, line_number=1).update(bbox_h=50)
        self.assert_no_sample()
