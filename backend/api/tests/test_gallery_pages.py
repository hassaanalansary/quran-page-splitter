"""The public viewer's reads: a published mushaf's pages, page images and page data.

Built on the drawn two-page mushaf of ``test_calibration_api`` (sura 2, ayat 5 and 6
on page 1, 7 and 8 on page 2, three words each). What matters here:

* an unpublished mushaf stays invisible to everyone but its owner, on every route;
* a published one reads signed out, and may be kept by caches; an owner's private
  preview may not;
* a page's data is its ``mushaf-export/v2`` document, plus the line images' URLs and
  each aya's text and ending.
"""

from django.test import Client

from api.models import Line, Mushaf, Page, Segment, VisibilityChoices
from api.services.exports import export_page
from api.tests.helpers import default_user, make_user
from api.tests.test_data_export import ExportTestCase


class GalleryPagesTestCase(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.anonymous = Client()

    def publish(self) -> None:
        Mushaf.objects.filter(pk=self.mushaf.pk).update(visibility=VisibilityChoices.PUBLISHED)

    def path(self, suffix: str = "") -> str:
        return f"/api/gallery/{self.mushaf.id}/pages{suffix}"

    def every_route(self) -> list[str]:
        return [self.path(), self.path("/1"), self.path("/1/image")]


class AccessTests(GalleryPagesTestCase):
    def test_a_published_mushaf_reads_signed_out(self):
        self.publish()
        pages = self.anonymous.get(self.path())
        self.assertEqual(pages.status_code, 200)
        self.assertEqual([page["page_number"] for page in pages.json()], [1, 2])
        self.assertEqual(pages.json()[0]["suras"][0]["number"], 2)

        image = self.anonymous.get(self.path("/1/image"))
        self.assertEqual((image.status_code, image["Content-Type"]), (200, "image/png"))
        self.assertTrue(image.content.startswith(b"\x89PNG"))

        data = self.anonymous.get(self.path("/1"))
        self.assertEqual(data.status_code, 200)
        self.assertEqual(data.json()["page"]["schema"], "mushaf-export/v2")

    def test_an_unpublished_mushaf_is_not_found_by_strangers(self):
        stranger = Client()
        stranger.force_login(make_user("stranger@example.com"))
        for client, who in ((self.anonymous, "signed out"), (stranger, "another account")):
            for path in self.every_route():
                with self.subTest(who=who, path=path):
                    self.assertEqual(client.get(path).status_code, 404)

    def test_its_owner_reads_an_unpublished_mushaf_that_no_cache_keeps(self):
        for path in self.every_route():
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], "private, no-cache")

    def test_a_published_mushaf_may_be_kept_by_caches(self):
        self.publish()
        self.assertEqual(self.anonymous.get(self.path())["Cache-Control"], "public, max-age=300")
        self.assertEqual(self.anonymous.get(self.path("/1"))["Cache-Control"], "public, max-age=300")
        self.assertEqual(self.anonymous.get(self.path("/1/image"))["Cache-Control"], "public, max-age=86400")

    def test_a_page_outside_the_quran_range_is_not_found(self):
        self.publish()
        for number in (0, 3):
            for suffix in (f"/{number}", f"/{number}/image"):
                with self.subTest(path=suffix):
                    self.assertEqual(self.anonymous.get(self.path(suffix)).status_code, 404)

    def test_an_unprocessed_page_shows_its_scan_but_has_no_data(self):
        self.publish()
        Page.objects.filter(mushaf=self.mushaf, page_number=2).delete()
        self.assertEqual(self.anonymous.get(self.path("/2/image")).status_code, 200)
        self.assertEqual(self.anonymous.get(self.path("/2")).status_code, 404)

    def test_the_routes_never_write(self):
        self.publish()
        for path in self.every_route():
            with self.subTest(path=path):
                self.assertEqual(self.anonymous.post(path).status_code, 405)


class PageDataTests(GalleryPagesTestCase):
    def setUp(self):
        super().setUp()
        self.publish()

    def read(self, number: int = 1) -> dict:
        response = self.anonymous.get(self.path(f"/{number}"))
        self.assertEqual(response.status_code, 200, response.content)
        data: dict = response.json()
        return data

    def test_a_page_never_calibrated_says_so_and_names_its_ayat(self):
        data = self.read()
        self.assertEqual(data["page"]["calibration"], {"state": "none"})
        self.assertEqual(
            data["ayat"],
            [
                {"sura": 2, "aya": 5, "text": "w1 w2 w3", "word_count": 3, "ends_on_page": 1},
                {"sura": 2, "aya": 6, "text": "w4 w5 w6", "word_count": 3, "ends_on_page": 1},
            ],
        )
        self.assertEqual(data["line_images"], {})

    def test_the_last_aya_runs_to_the_end_of_the_text(self):
        """Aya 8 is the last aya there is, so no next aya bounds it: it runs to word 12."""
        self.assertEqual(self.read(2)["ayat"][1]["text"], "w10 w11 w12")

    def test_an_aya_running_over_the_page_ends_on_the_page_that_closes_it(self):
        Segment.objects.filter(line__page__page_number=1, line__line_number=2).update(has_separator=False)
        Segment.objects.filter(line__page__page_number=2, line__line_number=1).update(aya_number=6)
        self.assertEqual(self.read()["ayat"][1]["ends_on_page"], 2)

    def test_an_aya_nobody_closes_ends_nowhere_yet(self):
        Segment.objects.filter(line__page__page_number=1, line__line_number=2).update(has_separator=False)
        self.assertIsNone(self.read()["ayat"][1]["ends_on_page"])

    def test_a_mushaf_without_a_riwaya_has_no_aya_text(self):
        Mushaf.objects.filter(pk=self.mushaf.pk).update(rawi=None)
        aya = self.read()["ayat"][0]
        self.assertEqual((aya["text"], aya["word_count"], aya["ends_on_page"]), (None, None, 1))

    def test_a_confirmed_page_carries_its_blobs_as_the_export_does(self):
        self.confirm_typed()
        page = self.read()["page"]
        self.assertEqual(page["calibration"]["state"], "confirmed")
        [mark] = [blob for blob in page["lines"][0]["blobs"] if blob["class"] == "mark"]
        self.assertEqual((mark["type"], mark["words"]), ("fatha", [1]))
        self.assertEqual(page["lines"][0]["words"][0]["ref"], "2:5:1")

    def test_exported_lines_come_with_their_image_urls(self):
        export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        urls = self.read()["line_images"]
        self.assertEqual(sorted(urls), ["1", "2"])
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        self.assertTrue(urls["1"].split("?v=")[0].endswith(line.line_png.name))
