"""Tests for the one-page export (transparent line PNGs) + the coordinates document.
The whole mushaf's export is a job: test_line_export."""

import io
import zipfile
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from ninja.errors import HttpError
from PIL import Image

from api.models import ActivityEvent, ActivityTypeChoices, Line, LinePngDpiChoices, LinePngSizeChoices, ProcessingRun
from api.services import coordinates, editing, export
from api.services import mushaf as mushaf_service
from api.services.exports import export_page
from api.services.exports.render_page import RenderedLine, cut_page_lines, encode_page_lines
from api.tests.helpers import (
    MediaTestCase,
    bare_mushaf,
    default_user,
    make_pdf_bytes,
    make_png_bytes,
)
from core.imaging.ink_alpha import is_ink_alpha_png, scale_size
from quran.services import suras


class ExportLinesTestCase(MediaTestCase):
    """A mushaf of a blank two-page PDF whose page 1 holds one sura header."""

    def setUp(self):
        suras.seed_reference_data()
        created = mushaf_service.create_mushaf(
            pdf_file=SimpleUploadedFile("m.pdf", make_pdf_bytes(2), "application/pdf"),
            name="Export",
            qiraa=None,
            first_quran_pdf_page=1,
            last_quran_pdf_page=None,
            owner=default_user(),
        )
        self.mushaf = mushaf_service.get_mushaf(created["mushaf"]["id"], user=default_user())
        run = ProcessingRun.objects.create(
            mushaf=self.mushaf,
            settings={"start_sura": 1, "start_aya": 1},
            page_range_start=1,
            page_range_end=1,
            status="completed",
        )
        self.page = coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=1,
            run=run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [
                    {
                        "line_number": 1,
                        "type": "sura_header",
                        "sura_number": 1,
                        "line_bbox": {"x": 100, "y": 100, "w": 200, "h": 50},
                    }
                ],
            },
        )


class ExportLinesTests(ExportLinesTestCase):
    def test_exports_png_and_sets_path(self):
        result = export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        self.assertEqual(result["exported"], 1)
        line = self.page.lines.get(line_number=1)
        self.assertTrue(line.line_png)
        self.assertTrue(line.line_png.name.endswith(".png"))
        event = ActivityEvent.objects.get(mushaf=self.mushaf, type=ActivityTypeChoices.LINES_EXPORTED)
        self.assertEqual(event.payload, {"page_number": 1, "exported": 1})

    def test_export_applies_erase_stroke(self):
        self.page.lines.get(line_number=1).erase_strokes.create(brush_size=10, points=[[120, 120], [140, 140]])
        result = export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        self.assertEqual(result["exported"], 1)

    def test_missing_page_rejected(self):
        with self.assertRaises(HttpError):
            export_page.export_lines(mushaf_id=self.mushaf.id, page_number=5, user=default_user())

    def test_exported_png_url_on_page_data(self):
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        data = coordinates.page_to_dict(self.page)
        line = self.page.lines.get(line_number=1)
        self.assertEqual(
            data["lines"][0]["line_png"],
            f"/media/{line.line_png.name}?v={int(line.updated_at.timestamp() * 1000)}",
        )

    def test_re_export_saves_over_the_same_file(self):
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        name = self.page.lines.get(line_number=1).line_png.name
        result = export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        line = self.page.lines.get(line_number=1)
        self.assertEqual(line.line_png.name, name)
        folder = Path(settings.MEDIA_ROOT) / Path(name).parent
        self.assertEqual([path.name for path in folder.iterdir()], ["line-01.png"])
        # The URL carries the version of this export, so a browser that kept the
        # first cut fetches the new one.
        self.assertEqual(
            result["lines"][0]["line_png"],
            f"/media/{name}?v={int(line.updated_at.timestamp() * 1000)}",
        )

    def test_a_line_deleted_while_its_page_is_exported_does_not_come_back(self):
        rendered = encode_page_lines(cut_page_lines(self.mushaf, self.page, "box"), 300)
        self.page.lines.all().delete()
        export_page.store_line_pngs(self.page, rendered)
        self.assertFalse(self.page.lines.exists())

    def test_more_lines_do_not_take_more_statements(self):
        """A page's rows are written together. In a container every statement is a trip to
        the droplet's database."""

        def count_statements(lines: int) -> int:
            box = {"x": 100, "y": 100, "w": 200, "h": 50}
            page = coordinates.write_coords_to_page(
                mushaf=self.mushaf,
                page_number=2,
                run=self.page.last_run,
                coord_page={
                    "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                    "lines": [{"line_number": n, "type": "text", "line_bbox": box} for n in range(1, lines + 1)],
                },
            )
            rendered = [RenderedLine(line, b"png", line.line_number, 20) for line in page.lines.all()]
            with CaptureQueriesContext(connection) as statements:
                export_page.store_line_pngs(page, rendered)
            return len(statements)

        self.assertEqual(count_statements(lines=2), count_statements(lines=15))
        folder = f"mushafs/{self.mushaf.id}/lines/page-0002"
        self.assertEqual(
            list(
                Line.objects.filter(page__mushaf=self.mushaf, page__page_number=2)
                .order_by("line_number")
                .values_list("line_png", "line_png_trim_top", "line_png_trim_bottom")
            ),
            [(f"{folder}/line-{n:02d}.png", n, 20) for n in range(1, 16)],
        )

    def test_the_zip_of_a_page_holds_its_exported_lines(self):
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        filename, buffer = export.build_lines_zip_of_page(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        self.assertEqual(filename, "Export-p0001-lines.zip")
        with zipfile.ZipFile(buffer) as archive:
            self.assertEqual(archive.namelist(), ["page-0001/line-01.png"])
            self.assertTrue(archive.read("page-0001/line-01.png").startswith(b"\x89PNG"))
        buffer.close()
        with self.assertRaises(HttpError):
            export.build_lines_zip_of_page(mushaf_id=self.mushaf.id, page_number=2, user=default_user())

    def test_the_zip_of_a_page_never_exported_is_refused(self):
        with self.assertRaises(HttpError):
            export.build_lines_zip_of_page(mushaf_id=self.mushaf.id, page_number=1, user=default_user())


class LinePngFormatTests(ExportLinesTestCase):
    """What a line PNG is written as: ink as alpha for text, colour for a sura header,
    at the mushaf's resolution."""

    def setUp(self):
        super().setUp()
        coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=1,
            run=self.page.last_run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [
                    {
                        "line_number": 1,
                        "type": "sura_header",
                        "sura_number": 1,
                        "line_bbox": {"x": 100, "y": 100, "w": 200, "h": 50},
                    },
                    {"line_number": 2, "type": "text", "line_bbox": {"x": 100, "y": 160, "w": 200, "h": 45}},
                ],
            },
        )

    def export_and_open(self) -> list[Image.Image]:
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        images = []
        for line in self.page.lines.order_by("line_number"):
            with line.line_png.open("rb") as handle:
                image = Image.open(handle)
                image.load()
                images.append(image)
        return images

    def test_the_images_the_app_shows_are_300_dpi_whatever_the_mushaf_exports_at(self):
        self.assertEqual(self.mushaf.line_png_dpi, LinePngDpiChoices.DPI_200)
        self.assertEqual([image.size for image in self.export_and_open()], [(400, 50), (400, 45)])

    def test_a_page_cut_once_is_written_at_any_resolution(self):
        cut_page = cut_page_lines(self.mushaf, self.page, "box")
        for dpi in LinePngDpiChoices.values:
            sizes = [Image.open(io.BytesIO(item.png)).size for item in encode_page_lines(cut_page, dpi)]
            self.assertEqual(sizes, [scale_size(size, dpi) for size in ((400, 50), (400, 45))])

    def test_text_is_ink_as_alpha_and_a_sura_header_keeps_its_colour(self):
        header, text = self.export_and_open()
        self.assertTrue(is_ink_alpha_png(text))
        self.assertFalse(is_ink_alpha_png(header))


class EncodeLinePngTests(SimpleTestCase):
    @staticmethod
    def grey_line() -> Image.Image:
        pixels = np.full((30, 60, 4), 255, dtype=np.uint8)
        pixels[..., 3] = 0
        pixels[10:20, 10:50] = (32, 32, 32, 255)
        return Image.fromarray(pixels, "RGBA")

    def test_text_printed_in_grey_is_written_as_solid_ink(self):
        data = export.encode_line_png(self.grey_line(), line_type="text", ink_black=32, dpi=300)
        alpha = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA").getchannel("A"))
        self.assertEqual((alpha[15, 30], alpha[0, 0]), (255, 0))

    def test_a_besmella_is_text_too(self):
        data = export.encode_line_png(self.grey_line(), line_type="besmella", ink_black=32, dpi=300)
        self.assertTrue(is_ink_alpha_png(Image.open(io.BytesIO(data))))

    def test_a_sura_header_keeps_its_colours(self):
        data = export.encode_line_png(self.grey_line(), line_type="sura_header", ink_black=32, dpi=300)
        pixels = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))
        self.assertEqual(tuple(pixels[15, 30]), (32, 32, 32, 255))

    def test_150_dpi_halves_the_line(self):
        data = export.encode_line_png(self.grey_line(), line_type="text", ink_black=32, dpi=150)
        self.assertEqual(Image.open(io.BytesIO(data)).size, (30, 15))


class CoordinatesJsonTests(TestCase):
    def setUp(self):
        suras.seed_reference_data()
        self.mushaf = bare_mushaf("Coord Doc")
        run = ProcessingRun.objects.create(
            mushaf=self.mushaf,
            settings={"start_sura": 1, "start_aya": 1},
            page_range_start=1,
            page_range_end=1,
            status="completed",
        )
        coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=1,
            run=run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [
                    {
                        "line_number": 1,
                        "type": "text",
                        "line_bbox": {"x": 5, "y": 10, "w": 200, "h": 30},
                        "segments": [
                            {"bbox": {"x": 100, "w": 100}, "has_separator": True, "aya_number": 1, "sura_number": 1},
                            {"bbox": {"x": 5, "w": 90}, "has_separator": False, "aya_number": 2, "sura_number": 1},
                        ],
                    },
                    {
                        "line_number": 2,
                        "type": "text",
                        "line_bbox": {"x": 5, "y": 45, "w": 200, "h": 30},
                        "segments": [
                            {"bbox": {"x": 5, "w": 195}, "has_separator": True, "aya_number": 2, "sura_number": 1},
                        ],
                    },
                ],
            },
        )

    def test_document_shape_and_aya_grouping(self):
        # write_coords_to_page stores structure with null sura/aya; a processing
        # run fills them by renumbering once it finishes, so do the same here.
        coordinates.renumber_mushaf(self.mushaf)
        filename, doc = export.coordinates_json(self.mushaf.id, user=default_user())
        self.assertEqual(filename, "Coord-Doc-coordinates.json")  # space sanitized
        self.assertEqual(doc["schema"], "aya-bbox/v1")
        self.assertEqual(doc["mushaf"]["name"], "Coord Doc")

        [page] = doc["pages"]
        self.assertEqual(page["page"], 1)
        self.assertEqual([a["aya"] for a in page["ayas"]], [1, 2])  # reading order
        by_key = {(a["sura"], a["aya"]): a for a in page["ayas"]}
        # aya 1: one segment; x/w from the segment, y/h from its line
        self.assertEqual(by_key[(1, 1)]["rects"], [{"x": 100, "y": 10, "w": 100, "h": 30}])
        # aya 2 spans lines 1 and 2 → both rects grouped under one entry
        self.assertEqual(len(by_key[(1, 2)]["rects"]), 2)
        self.assertEqual(by_key[(1, 2)]["rects"][1], {"x": 5, "y": 45, "w": 195, "h": 30})

    def test_a_padded_cut_leaves_the_aya_heights_alone(self):
        """Finalize pads line 1 into its neighbours; the ayat on it keep the line's band."""
        coordinates.renumber_mushaf(self.mushaf)
        editing.save_finalize(
            user=default_user(),
            mushaf_id=self.mushaf.id,
            page_number=1,
            line_edits=[{"line_number": 1, "bbox_override": {"x": 5, "y": 2, "w": 200, "h": 46}}],
        )
        _, doc = export.coordinates_json(self.mushaf.id, user=default_user())
        [page] = doc["pages"]
        by_key = {(a["sura"], a["aya"]): a for a in page["ayas"]}
        self.assertEqual(by_key[(1, 1)]["rects"], [{"x": 100, "y": 10, "w": 100, "h": 30}])

    def test_pages_without_ayas_are_omitted(self):
        empty = bare_mushaf("Coord Empty")
        _, doc = export.coordinates_json(empty.id, user=default_user())
        self.assertEqual(doc["pages"], [])


class UniformSizeExportTests(MediaTestCase):
    """`Mushaf.line_png_size` "uniform": every line of a page exported at one size.

    The rule that matters is that padding only ever *adds* transparent space —
    a short line must come out with its pixels intact, never cropped to fit.
    """

    def setUp(self):
        suras.seed_reference_data()
        created = mushaf_service.create_mushaf(
            pdf_file=SimpleUploadedFile("m.pdf", make_pdf_bytes(2), "application/pdf"),
            name="Uniform",
            qiraa=None,
            first_quran_pdf_page=1,
            last_quran_pdf_page=None,
            owner=default_user(),
        )
        self.mushaf = mushaf_service.get_mushaf(created["mushaf"]["id"], user=default_user())
        run = ProcessingRun.objects.create(
            mushaf=self.mushaf,
            settings={"start_sura": 1, "start_aya": 1},
            page_range_start=1,
            page_range_end=1,
            status="completed",
        )
        # Two lines of deliberately different height on the same page.
        self.page = coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=1,
            run=run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [
                    {
                        "line_number": 1,
                        "type": "text",
                        "line_bbox": {"x": 100, "y": 40, "w": 200, "h": 40},
                    },
                    {
                        "line_number": 2,
                        "type": "text",
                        "line_bbox": {"x": 100, "y": 120, "w": 200, "h": 90},
                    },
                ],
            },
        )

    def _sizes(self) -> list[tuple[int, int]]:
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        sizes = []
        for line in self.page.lines.order_by("line_number"):
            with line.line_png.open("rb") as handle:
                sizes.append(Image.open(handle).size)
        return sizes

    def _set_uniform(self, value: bool) -> None:
        self.mushaf.line_png_size = LinePngSizeChoices.UNIFORM if value else LinePngSizeChoices.BOX
        self.mushaf.save(update_fields=["line_png_size"])

    def test_off_by_default_and_heights_differ(self):
        self.assertEqual(self.mushaf.line_png_size, LinePngSizeChoices.BOX)
        heights = [h for _, h in self._sizes()]
        self.assertNotEqual(heights[0], heights[1])

    def test_a_tight_export_of_a_line_with_no_ink_keeps_its_box_and_records_no_trim(self):
        self.mushaf.line_png_size = LinePngSizeChoices.TIGHT
        self.mushaf.save(update_fields=["line_png_size"])
        self.assertEqual([h for _, h in self._sizes()], [40, 90])  # the test PDF is blank
        trims = list(self.page.lines.values_list("line_png_trim_top", "line_png_trim_bottom"))
        self.assertEqual(trims, [(0, 0), (0, 0)])

    def test_a_tight_uniform_export_without_ink_pads_every_line_to_the_tallest_box(self):
        # The test PDF is blank, so no line can be cut: each keeps its box, and the
        # page's one size is its tallest line's.
        self.mushaf.line_png_size = LinePngSizeChoices.TIGHT_UNIFORM
        self.mushaf.save(update_fields=["line_png_size"])
        self.assertEqual([h for _, h in self._sizes()], [90, 90])
        trims = list(self.page.lines.values_list("line_png_trim_top", "line_png_trim_bottom"))
        self.assertEqual(trims, [(0, 0), (0, 0)])

    def test_on_gives_every_line_the_same_size(self):
        self._set_uniform(True)
        sizes = self._sizes()
        self.assertEqual(sizes[0], sizes[1])

    def test_the_canvas_matches_the_tallest_line_and_crops_nothing(self):
        tall = max(h for _, h in self._sizes())
        self._set_uniform(True)
        padded = self._sizes()
        self.assertTrue(all(h == tall for _, h in padded), "canvas is not the tallest line's height")

    def test_the_padding_is_transparent_and_the_line_is_centred(self):
        self._set_uniform(True)
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())
        short = self.page.lines.get(line_number=1)
        with short.line_png.open("rb") as handle:
            rgba = Image.open(handle).convert("RGBA")
            rgba.load()

        alpha = rgba.getchannel("A")
        # The line was 40px tall on a canvas of 90 -> 25 blank rows top and bottom.
        pad = (rgba.height - 40) // 2
        self.assertGreater(pad, 0)
        top_band = alpha.crop((0, 0, rgba.width, pad))
        bottom_band = alpha.crop((0, rgba.height - pad, rgba.width, rgba.height))
        self.assertEqual(top_band.getextrema(), (0, 0), "top padding is not fully transparent")
        self.assertEqual(bottom_band.getextrema(), (0, 0), "bottom padding is not fully transparent")


class CropToInkRowsTests(SimpleTestCase):
    """`line_png_size` "tight": a line image cut to its first and last inked row."""

    def test_empty_rows_come_off_top_and_bottom_and_the_width_stays(self):
        rgba = Image.new("RGBA", (30, 20), (0, 0, 0, 0))
        rgba.putpixel((3, 5), (0, 0, 0, 255))
        rgba.putpixel((25, 14), (0, 0, 0, 255))
        cut, top, bottom = export.crop_to_ink_rows(rgba)
        self.assertEqual((cut.size, top, bottom), ((30, 10), 5, 5))
        self.assertEqual(cut.getpixel((3, 0))[3], 255)
        self.assertEqual(cut.getpixel((25, 9))[3], 255)

    def test_a_line_with_no_ink_left_comes_back_whole(self):
        rgba = Image.new("RGBA", (30, 20), (0, 0, 0, 0))
        cut, top, bottom = export.crop_to_ink_rows(rgba)
        self.assertEqual((cut.size, top, bottom), ((30, 20), 0, 0))


class MediaLayoutTests(MediaTestCase):
    """Everything a mushaf owns lives under mushafs/<id>/ — except the shared PDF."""

    def setUp(self):
        suras.seed_reference_data()
        created = mushaf_service.create_mushaf(
            pdf_file=SimpleUploadedFile("m.pdf", make_pdf_bytes(2), "application/pdf"),
            name="Layout",
            qiraa=None,
            first_quran_pdf_page=1,
            last_quran_pdf_page=None,
            owner=default_user(),
        )
        self.mushaf = mushaf_service.get_mushaf(created["mushaf"]["id"], user=default_user())

    def test_the_pdf_is_content_addressed_outside_the_mushaf_directory(self):
        """Shared by hash so gallery copies and repeat uploads stay free."""
        self.assertEqual(self.mushaf.pdf_file.name, f"pdfs/{self.mushaf.pdf_sha256}.pdf")

    def test_the_thumbnail_lives_in_the_mushaf_directory(self):
        self.assertEqual(self.mushaf.thumbnail.name, f"mushafs/{self.mushaf.id}/thumbnail.png")

    def test_templates_live_in_the_mushaf_directory(self):
        mushaf_service.upsert_template(
            user=default_user(),
            mushaf_id=self.mushaf.id,
            template_type="sura_header",
            image=SimpleUploadedFile("t.png", make_png_bytes((20, 20)), "image/png"),
            ignore_x=None,
            ignore_y=None,
            ignore_w=None,
            ignore_h=None,
        )
        template = self.mushaf.templates.get(type="sura_header")
        self.assertEqual(template.image.name, f"mushafs/{self.mushaf.id}/templates/sura_header.png")

    def test_line_pngs_mirror_the_zip_layout(self):
        run = ProcessingRun.objects.create(
            mushaf=self.mushaf,
            settings={"start_sura": 1, "start_aya": 1},
            page_range_start=1,
            page_range_end=1,
            status="completed",
        )
        page = coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=1,
            run=run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [{"line_number": 3, "type": "text", "line_bbox": {"x": 10, "y": 20, "w": 200, "h": 40}}],
            },
        )
        export_page.export_lines(mushaf_id=self.mushaf.id, page_number=1, user=default_user())

        line = page.lines.get(line_number=3)
        self.assertEqual(
            line.line_png.name,
            f"mushafs/{self.mushaf.id}/lines/page-0001/line-03.png",
        )
