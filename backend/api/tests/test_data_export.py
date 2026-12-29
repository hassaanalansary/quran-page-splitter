"""Tests for the full data export (schema mushaf-export/v2).

Built on the drawn pages of ``test_calibration_api``: every line holds three
letter-sized rectangles (one word each), a dot over the first and an aya ring. The
line boxes start at page x 100, which is also where each line's PNG is cut, so a
PNG's x is the page's less 100 and its y the page's less the line's top. One page's
export holds the stored line images, which are 300 dpi like the page; ResolutionTests
covers the other resolutions, which only a whole mushaf's copy has.
"""

import io
import json
import uuid
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from unittest import mock

import numpy as np
from django.test import Client
from PIL import Image, ImageDraw

from api.models import Line, LinePngSizeChoices, LineWord, Mushaf, MushafExport, Page, VisibilityChoices
from api.services import calibration_snapshots as snapshots
from api.services import editing
from api.services.exports import export_page
from api.services.exports.render_page import cut_page_lines, encode_page_lines
from api.services.jobs.kinds.line_export import start_line_export_job
from api.tests.helpers import default_user
from api.tests.test_calibration_api import BODIES, DOT, FUSED, LINE_TOPS, RING, CalibrationApiTestCase, drawn_pages
from core import pdf


class ExportTestCase(CalibrationApiTestCase):
    def export(self, client: Client | None = None, *, base: str = "mushafs", page: int = 1, **query) -> zipfile.ZipFile:
        """One page's export.zip. The whole mushaf's is made by a job: test_line_export."""
        response = (client or self.client).get(f"/api/{base}/{self.mushaf.id}/export.zip", {"page": page, **query})
        self.assertEqual(response.status_code, 200)
        self.assertIn("-export.zip", response["Content-Disposition"])
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        self.assertIsNone(archive.testzip())
        return archive

    @staticmethod
    def page(archive: zipfile.ZipFile, number: int) -> dict:
        return json.loads(archive.read(f"pages/page-{number:04d}.json"))

    @staticmethod
    def pixels(archive: zipfile.ZipFile, name: str) -> np.ndarray:
        return snapshots.decode_labels(Image.open(io.BytesIO(archive.read(name))))

    def confirm_typed(self) -> None:
        """Process page 1 and confirm it, its first line's dot typed a fatha by hand."""
        self.process(1)
        body = self.draft(self.document(1))
        dot = self.draft_blob_of(body, DOT[0])
        dot["decided"] = {"paws": [], "marks": ["fatha"]}
        self.assertEqual(self.confirm(1, body).status_code, 200)

    @contextmanager
    def draw_ink_at(self, rows: list[tuple[int, int]]) -> Iterator[None]:
        """Every page rendered with ink on each line's ``(first, last)`` rows.

        The export renders the PDF itself, and the PDF is blank here.
        """
        render_page_from = pdf.render_page_from

        def inked(*args, **kwargs) -> bytes:
            image = Image.open(io.BytesIO(render_page_from(*args, **kwargs))).convert("RGB")
            for top, (first, last) in zip(LINE_TOPS, rows, strict=False):
                ImageDraw.Draw(image).rectangle((150, top + first, 300, top + last), fill=(0, 0, 0))
            out = io.BytesIO()
            image.save(out, format="PNG")
            return out.getvalue()

        with mock.patch("api.services.page_images.open_images.render_page_from", side_effect=inked):
            yield

    def export_lines_inked_at(self, rows: list[tuple[int, int]]) -> None:
        """Export page 1's line PNGs with that ink on them."""
        with self.draw_ink_at(rows):
            export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)

    def draft_blob_of(self, body: dict, left: int) -> dict:
        document = self.document(1)
        ident = self.blob_at(document["lines"][0], left)["id"]
        return next(blob for blob in body["lines"][0]["blobs"] if blob["id"] == ident)


class ConfirmedPageTests(ExportTestCase):
    def setUp(self):
        super().setUp()
        self.confirm_typed()
        self.archive = self.export()
        self.line = self.page(self.archive, 1)["lines"][0]

    def test_a_confirmed_page_carries_every_blob_with_its_class_and_type(self):
        page = self.page(self.archive, 1)
        self.assertEqual((page["schema"], page["calibration"]["state"]), ("mushaf-export/v2", "confirmed"))
        self.assertFalse(page["calibration"]["stale"])
        blobs = self.line["blobs"]
        self.assertEqual(sorted(blob["class"] for blob in blobs), ["body", "body", "body", "mark", "ornament"])
        [mark] = [blob for blob in blobs if blob["class"] == "mark"]
        self.assertEqual((mark["type"], mark["type_by"], mark["words"]), ("fatha", "person", [1]))
        [ring] = [blob for blob in blobs if blob["class"] == "ornament"]
        self.assertEqual(ring["aya"], "2:5")
        self.assertNotIn("words", ring)
        bodies = sorted((blob for blob in blobs if blob["class"] == "body"), key=lambda blob: -blob["box"]["page"][0])
        self.assertEqual([blob["words"] for blob in bodies], [[1], [2], [3]])
        self.assertEqual({blob["paws"] for blob in bodies}, {1})

    def test_every_rectangle_comes_in_page_and_png_pixels(self):
        top = LINE_TOPS[0]
        self.assertEqual(self.line["png"]["crop"], [100, top, 600, 40])
        self.assertEqual((self.line["png"]["size"], self.line["png"]["offset"]), ([600, 40], [0, 0]))
        first = self.line["words"][0]
        self.assertEqual((first["id"], first["ref"], first["text"]), (1, "2:5:1", "w1"))
        self.assertEqual(first["box"]["page"], [BODIES[0][0], top, BODIES[0][1] - BODIES[0][0], 40])
        self.assertEqual(first["box"]["png"], [BODIES[0][0] - 100, 0, BODIES[0][1] - BODIES[0][0], 40])
        # Tight to its ink: the body's rectangle and the dot above it.
        self.assertEqual(first["ink"]["page"], [BODIES[0][0], top + 1, 30, 31])
        self.assertEqual(
            sorted(first["blobs"]), sorted(blob["id"] for blob in self.line["blobs"] if 1 in blob.get("words", []))
        )
        [aya] = self.line["ayat"]
        self.assertEqual((aya["sura"], aya["aya"], aya["ends_here"]), (2, 5, True))
        self.assertEqual(aya["box"]["png"], [RING[0] - 100, 0, 700 - RING[0], 40])

    def test_the_maps_say_which_word_and_blob_each_pixel_of_ink_is(self):
        self.assertEqual(
            self.line["maps"],
            {"words": "maps/words/page-0001/line-01.png", "blobs": "maps/blobs/page-0001/line-01.png"},
        )
        words = self.pixels(self.archive, self.line["maps"]["words"])
        blobs = self.pixels(self.archive, self.line["maps"]["blobs"])
        self.assertEqual(words.shape, (40, 600))
        by_left = {blob["box"]["page"][0]: blob["id"] for blob in self.line["blobs"]}
        for number, (left, right) in enumerate(BODIES, start=1):
            x, y = (left + right) // 2 - 100, 20  # inside the body's rectangle
            self.assertEqual((words[y, x], blobs[y, x]), (number, by_left[left]))
        self.assertEqual((words[2, DOT[0] + 2 - 100], blobs[2, DOT[0] + 2 - 100]), (1, by_left[DOT[0]]))
        # An ornament is ink of no word; background is nothing.
        self.assertEqual((words[15, RING[0] + 1 - 100], blobs[15, RING[0] + 1 - 100]), (0, by_left[RING[0]]))
        self.assertEqual((words[38, 5], blobs[38, 5]), (0, 0))

    def test_the_manifest_says_what_is_inside_and_how_to_read_it(self):
        manifest = json.loads(self.archive.read("manifest.json"))
        self.assertEqual(manifest["schema"], "mushaf-export/v2")
        self.assertEqual(manifest["types"], {"fatha": 1})
        self.assertEqual(
            [(entry["page"], entry["calibration"], entry["blobs"]) for entry in manifest["pages"]],
            [(1, "confirmed", 10)],
        )
        self.assertEqual(manifest["totals"]["by_calibration"], {"confirmed": 1})
        self.assertIn("README.txt", self.archive.namelist())


class SourceTests(ExportTestCase):
    def test_a_page_never_calibrated_exports_its_stored_cuts_and_no_blobs(self):
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=2, line_number=1)
        for position, (word, (left, right)) in enumerate(zip((7, 8, 9), BODIES, strict=True)):
            LineWord.objects.create(line=line, word_id=word, position=position, start_x=right, end_x=left)
        page = self.page(self.export(page=2), 2)
        self.assertEqual(page["calibration"], {"state": "none"})
        first = page["lines"][0]
        self.assertEqual(
            [(word["id"], word["ref"]) for word in first["words"]], [(7, "2:7:1"), (8, "2:7:2"), (9, "2:7:3")]
        )
        self.assertEqual((first["blobs"], first["maps"]), ([], {"words": None, "blobs": None}))
        self.assertIsNone(first["words"][0]["ink"])

    def test_an_unconfirmed_draft_is_exported_and_says_so(self):
        self.process(1)
        page = self.page(self.export(), 1)
        self.assertEqual(page["calibration"]["state"], "draft")
        self.assertEqual(len(page["lines"][0]["blobs"]), 5)

    def test_editing_a_confirmed_page_is_said(self):
        self.confirm_typed()
        self.assertEqual(self.put(1, self.draft(self.document(1))).status_code, 200)
        self.assertEqual(self.page(self.export(), 1)["calibration"]["state"], "edited")

    def test_a_blob_two_words_share_is_split_between_them_at_their_boxes(self):
        with drawn_pages(fused_page=1):
            self.client.post(self.url(1, "/process"))
        body = self.draft(self.document(1))
        fused = self.draft_blob_of(body, FUSED[0])
        fused.update(
            decided={"paws": [None, None], "marks": None},
            ownership_explicit=True,
            allocations=[{"word_id": 2, "paws": 1}, {"word_id": 3, "paws": 1}],
        )
        with drawn_pages(fused_page=1):
            saved = self.put(1, {**body, "realign": True})
        self.assertEqual(saved.status_code, 200, saved.content)
        archive = self.export()
        line = self.page(archive, 1)["lines"][0]
        words = self.pixels(archive, line["maps"]["words"])
        middle = (FUSED[0] + FUSED[1]) // 2
        self.assertEqual((words[20, middle + 5 - 100], words[20, middle - 5 - 100]), (2, 3))
        [shared] = [blob for blob in line["blobs"] if blob["box"]["page"][0] == FUSED[0]]
        self.assertEqual((shared["words"], shared["paws"]), ([2, 3], 2))

    def test_a_blob_cut_by_hand_is_split_by_its_pieces(self):
        with drawn_pages(fused_page=1):
            self.client.post(self.url(1, "/process"))
        body = self.draft(self.document(1))
        fused = self.draft_blob_of(body, FUSED[0])
        top = LINE_TOPS[0]
        fused.update(
            decided={"paws": [None, None], "marks": None},
            ownership_explicit=True,
            allocations=[{"word_id": 2, "paws": 1}, {"word_id": 3, "paws": 1}],
            # Straight down at x 470: word 2 keeps only 470-489, far right of the middle.
            cut={"lines": [[470, top + 2, 470, top + 38]], "owners": [2, 3]},
        )
        with drawn_pages(fused_page=1):
            saved = self.put(1, {**body, "realign": True})
        self.assertEqual(saved.status_code, 200, saved.content)
        archive = self.export()
        line = self.page(archive, 1)["lines"][0]
        words = self.pixels(archive, line["maps"]["words"])
        middle = (FUSED[0] + FUSED[1]) // 2
        # Between the middle and the cut the ink is word 3's now, not word 2's.
        self.assertEqual((words[20, 480 - 100], words[20, middle + 10 - 100], words[20, middle - 10 - 100]), (2, 3, 3))
        by_id = {word["id"]: word for word in line["words"]}
        self.assertEqual(by_id[2]["ink"]["page"], [470, top + 8, FUSED[1] - 470, 24])
        self.assertEqual(by_id[3]["ink"]["page"], [FUSED[0], top + 8, 470 - FUSED[0], 24])


class PlacementTests(ExportTestCase):
    def test_uniform_size_moves_every_png_rectangle_by_its_padding(self):
        self.confirm_typed()
        Mushaf.objects.filter(pk=self.mushaf.pk).update(line_png_size=LinePngSizeChoices.UNIFORM)
        Line.objects.filter(page__mushaf=self.mushaf, page__page_number=1, line_number=2).update(bbox_h=60)
        archive = self.export()
        page = self.page(archive, 1)
        line = page["lines"][0]
        self.assertEqual((line["png"]["size"], line["png"]["offset"]), ([600, 60], [0, 10]))
        # A word's slot is the whole PNG; its ink sits 10 rows down, as the padding put it.
        self.assertEqual(line["words"][0]["box"]["png"][1::2], [0, 60])
        self.assertEqual(line["words"][0]["ink"]["png"][1], line["words"][0]["ink"]["page"][1] - LINE_TOPS[0] + 10)
        self.assertEqual(self.pixels(archive, line["maps"]["words"])[30, (BODIES[0][0] + BODIES[0][1]) // 2 - 100], 1)
        # The line whose box changed is no longer what the page was processed from.
        self.assertTrue(page["calibration"]["stale"])

    def test_a_padded_cut_leaves_the_band_on_the_page_and_the_png_whole(self):
        """Finalize pads line 1 by 8 rows above and below. The PNG is cut from the padded
        box, but on the page the line, its aya and its words stay as tall as its band;
        in the PNG they are the whole PNG. Ink keeps its place in both."""
        self.confirm_typed()
        top = LINE_TOPS[0]
        editing.save_finalize(
            user=default_user(),
            mushaf_id=self.mushaf.id,
            page_number=1,
            line_edits=[{"line_number": 1, "bbox_override": {"x": 100, "y": top - 8, "w": 600, "h": 56}}],
        )
        line = self.page(self.export(), 1)["lines"][0]
        self.assertEqual(line["png"]["crop"], [100, top - 8, 600, 56])
        [aya] = line["ayat"]
        for box in (line["box"], aya["box"], line["words"][0]["box"]):
            self.assertEqual(box["page"][1::2], [top, 40])
            self.assertEqual(box["png"][1::2], [0, 56])
        dot = next(blob for blob in line["blobs"] if blob["class"] == "mark")
        self.assertEqual(dot["box"]["png"][1], dot["box"]["page"][1] - (top - 8))

    def test_a_tight_png_is_placed_at_the_rows_its_export_kept(self):
        self.confirm_typed()
        Mushaf.objects.filter(pk=self.mushaf.pk).update(line_png_size=LinePngSizeChoices.TIGHT)
        self.export_lines_inked_at([(8, 29)])
        line = Line.objects.get(page__mushaf=self.mushaf, page__page_number=1, line_number=1)
        self.assertEqual((line.line_png_trim_top, line.line_png_trim_bottom), (8, 10))

        archive = self.export()
        png = self.page(archive, 1)["lines"][0]["png"]
        kept = 22
        self.assertEqual(png["crop"], [100, LINE_TOPS[0] + 8, 600, kept])
        self.assertEqual((png["size"], png["offset"], png["outdated"]), ([600, kept], [0, 0], False))
        self.assertEqual(Image.open(io.BytesIO(archive.read(png["file"]))).size, (600, kept))
        manifest = json.loads(archive.read("manifest.json"))["mushaf"]
        self.assertEqual((manifest["png_size"], manifest["uniform_png_size"]), ("tight", False))

        # The box moves after the export: the stored PNG no longer fits its place.
        Line.objects.filter(pk=line.pk).update(bbox_h=50)
        png = self.page(self.export(), 1)["lines"][0]["png"]
        self.assertTrue(png["outdated"])

    def test_a_tight_uniform_png_is_cut_tight_then_centred_on_the_tallest_cut(self):
        self.confirm_typed()
        Mushaf.objects.filter(pk=self.mushaf.pk).update(line_png_size=LinePngSizeChoices.TIGHT_UNIFORM)
        # Line 1 keeps 22 rows, line 2 keeps 30: the page's canvas is 30 tall.
        self.export_lines_inked_at([(8, 29), (5, 34)])
        trims = list(
            Line.objects.filter(page__mushaf=self.mushaf, page__page_number=1)
            .order_by("line_number")
            .values_list("line_png_trim_top", "line_png_trim_bottom")
        )
        self.assertEqual(trims, [(8, 10), (5, 5)])

        archive = self.export()
        short, tall = (line["png"] for line in self.page(archive, 1)["lines"])
        self.assertEqual(short["crop"], [100, LINE_TOPS[0] + 8, 600, 22])
        self.assertEqual((short["size"], short["offset"], short["outdated"]), ([600, 30], [0, 4], False))
        self.assertEqual(tall["crop"], [100, LINE_TOPS[1] + 5, 600, 30])
        self.assertEqual((tall["size"], tall["offset"], tall["outdated"]), ([600, 30], [0, 0], False))

        rgba = Image.open(io.BytesIO(archive.read(short["file"]))).convert("RGBA")
        alpha = np.asarray(rgba.getchannel("A"))
        self.assertEqual(rgba.size, (600, 30))
        # The ink sits between 4 transparent rows above and 4 below.
        self.assertEqual(np.flatnonzero(alpha.any(axis=1)).tolist(), list(range(4, 26)))

        manifest = json.loads(archive.read("manifest.json"))["mushaf"]
        self.assertEqual((manifest["png_size"], manifest["uniform_png_size"]), ("tight_uniform", False))

    def test_exported_line_images_travel_with_their_placement(self):
        self.confirm_typed()
        export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        archive = self.export()
        png = self.page(archive, 1)["lines"][0]["png"]
        self.assertEqual((png["file"], png["exported"], png["outdated"]), ("lines/page-0001/line-01.png", True, False))
        self.assertEqual(Image.open(io.BytesIO(archive.read(png["file"]))).size, (600, 40))

        lean = self.export(images="false", maps="false")
        png = self.page(lean, 1)["lines"][0]["png"]
        self.assertEqual((png["file"], png["exported"]), (None, True))
        self.assertFalse(any(name.startswith(("lines/", "maps/")) for name in lean.namelist()))


class ResolutionTests(ExportTestCase):
    """A PNG written below 300 dpi: the page keeps its pixels, the PNG's are scaled.

    At 150 dpi a PNG pixel is two page pixels each way, so every number halves.
    """

    def export_whole_mushaf(self, dpi: int) -> zipfile.ZipFile:
        """The ``export.zip`` of a copy made by the job, at ``dpi``."""
        Mushaf.objects.filter(pk=self.mushaf.pk).update(line_png_dpi=dpi)
        start_line_export_job(Mushaf.objects.get(pk=self.mushaf.pk), reviewed_only=False, job_runner="inline")
        with MushafExport.objects.get().data_zip.open("rb") as handle:
            return zipfile.ZipFile(io.BytesIO(handle.read()))

    def test_a_150_dpi_png_halves_every_png_rectangle_and_keeps_the_page_ones(self):
        self.confirm_typed()
        with self.draw_ink_at([(8, 29)]):
            archive = self.export_whole_mushaf(150)
        page = self.page(archive, 1)
        line = page["lines"][0]
        png = line["png"]
        self.assertEqual(page["png_dpi"], 150)
        self.assertEqual(json.loads(archive.read("manifest.json"))["mushaf"]["png_dpi"], 150)
        self.assertEqual((png["crop"], png["size"], png["offset"]), ([100, LINE_TOPS[0], 600, 40], [300, 20], [0, 0]))
        self.assertEqual((png["outdated"], png["ink"]), (False, "alpha"))
        self.assertEqual(Image.open(io.BytesIO(archive.read(png["file"]))).size, (300, 20))

        def halve(x: int, y: int, w: int, h: int) -> list[int]:
            """A rect inside the line, page pixels from the PNG's corner, at 150 dpi:
            each end rounded half up."""
            return [(x + 1) // 2, (y + 1) // 2, (x + w + 1) // 2 - (x + 1) // 2, (y + h + 1) // 2 - (y + 1) // 2]

        x, _, w, _ = line["words"][0]["box"]["page"]
        png_x, _, png_w, _ = halve(x - 100, 0, w, 0)
        # A word's slot is the whole PNG's height.
        self.assertEqual(line["words"][0]["box"]["png"], [png_x, 0, png_w, 20])
        dot = next(blob for blob in line["blobs"] if blob["class"] == "mark")
        x, y, w, h = dot["box"]["page"]
        self.assertEqual(dot["box"]["png"], halve(x - 100, y - LINE_TOPS[0], w, h))

        words = self.pixels(archive, line["maps"]["words"])
        blobs = self.pixels(archive, line["maps"]["blobs"])
        self.assertEqual(words.shape, (20, 300))
        self.assertEqual(blobs.shape, (20, 300))
        # A map is never blended: each id it holds is one the line has.
        self.assertTrue(set(np.unique(blobs)) <= {0} | {blob["id"] for blob in line["blobs"]})
        # Row 10 is the line's row 20, inside the first word's letter.
        self.assertEqual(words[10, ((BODIES[0][0] + BODIES[0][1]) // 2 - 100) // 2], 1)

    def test_a_line_image_stored_below_300_dpi_reads_as_outdated_until_it_is_exported_again(self):
        """As exports before 2026-12-25 stored them: at the resolution of their copy."""
        page = Page.objects.get(mushaf=self.mushaf, page_number=1)
        export_page.store_line_pngs(page, encode_page_lines(cut_page_lines(self.mushaf, page, "box"), 200))
        document = self.page(self.export(), 1)
        png = document["lines"][0]["png"]
        self.assertEqual((document["png_dpi"], png["size"], png["outdated"]), (300, [600, 40], True))
        export_page.export_lines(user=default_user(), mushaf_id=self.mushaf.id, page_number=1)
        self.assertFalse(self.page(self.export(), 1)["lines"][0]["png"]["outdated"])


class ScopeTests(ExportTestCase):
    def test_one_page_or_none_at_all(self):
        archive = self.export(page=2)
        self.assertEqual(
            sorted(name for name in archive.namelist() if name.startswith("pages/")), ["pages/page-0002.json"]
        )
        self.assertEqual(self.client.get(f"/api/mushafs/{self.mushaf.id}/export.zip", {"page": 9}).status_code, 404)

    def test_the_gallery_exports_a_published_mushaf_only(self):
        anonymous = Client()
        url = f"/api/gallery/{self.mushaf.id}/export.zip"
        self.assertEqual(anonymous.get(url, {"page": 1}).status_code, 404)
        Mushaf.objects.filter(pk=self.mushaf.pk).update(visibility=VisibilityChoices.PUBLISHED)
        self.assertIn("pages/page-0001.json", self.export(anonymous, base="gallery").namelist())

    def test_someone_elses_private_mushaf_is_not_found(self):
        self.assertEqual(self.client.get(f"/api/mushafs/{uuid.uuid4()}/export.zip").status_code, 404)
