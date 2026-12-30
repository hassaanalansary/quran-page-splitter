"""Tests for api.services.coordinates (engine coordinate dict -> DB rows)."""

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from api.models import Line, Mushaf, ProcessingRun, Segment
from api.services import coordinates
from api.tests.helpers import default_user
from quran.services import suras


def _coord_page() -> dict:
    return {
        "page_number": 1,
        "crop_box": {"x": 10, "y": 20, "w": 800, "h": 1000},
        "lines": [
            {
                "line_number": 1,
                "type": "sura_header",
                "sura_number": 2,
                "line_bbox": {"x": 1, "y": 2, "w": 3, "h": 4},
            },
            {
                "line_number": 2,
                "type": "besmella",
                "sura_number": 2,
                "line_bbox": {"x": 1, "y": 6, "w": 3, "h": 4},
            },
            {
                "line_number": 3,
                "type": "text",
                "line_bbox": {"x": 1, "y": 10, "w": 300, "h": 40},
                "separator_cuts": [150],
                "segments": [
                    {
                        "sura_number": 2,
                        "aya_number": 1,
                        "has_separator": True,
                        "is_continuation": False,
                        "bbox": {"x": 150, "y": 10, "w": 151, "h": 40},
                    },
                    {
                        "sura_number": 2,
                        "aya_number": 2,
                        "has_separator": False,
                        "is_continuation": True,
                        "bbox": {"x": 1, "y": 10, "w": 149, "h": 40},
                    },
                ],
            },
        ],
    }


class WriteCoordsToPageTests(TestCase):
    def setUp(self):
        suras.seed_reference_data()
        self.mushaf = Mushaf.objects.create(
            owner=default_user(),
            name="Coords",
            pdf_sha256="x",
            pdf_page_count=10,
            first_quran_pdf_page=1,
            last_quran_pdf_page=10,
        )
        self.run = ProcessingRun.objects.create(
            mushaf=self.mushaf, page_range_start=1, page_range_end=1, status="completed"
        )

    def _write(self, coord_page):
        return coordinates.write_coords_to_page(mushaf=self.mushaf, page_number=1, run=self.run, coord_page=coord_page)

    def test_creates_page_with_crop_bbox(self):
        page = self._write(_coord_page())
        self.assertEqual((page.bbox_x, page.bbox_y, page.bbox_w, page.bbox_h), (10, 20, 800, 1000))
        self.assertEqual(page.last_run_id, self.run.id)
        self.assertEqual(page.lines.count(), 3)

    def test_translates_besmella_to_besmella(self):
        page = self._write(_coord_page())
        types = list(page.lines.order_by("line_number").values_list("type", flat=True))
        self.assertEqual(types, ["sura_header", "besmella", "text"])

    def test_leaves_numbering_to_the_walk(self):
        """Detection writes structure; it does not number anything.

        A run only ever sees its own page range and would number it from its own
        seed, so letting it write these columns is what lets two runs disagree.
        They stay null until ``renumber_mushaf`` fills them — visibly missing
        rather than quietly wrong.
        """
        page = self._write(_coord_page())
        self.assertEqual(set(page.lines.values_list("sura_id", flat=True)), {None})
        segments = page.lines.get(line_number=3).segments.all()
        self.assertEqual({s.aya_number for s in segments}, {None})

    def test_segments_persisted_in_order(self):
        page = self._write(_coord_page())
        segments = list(page.lines.get(line_number=3).segments.order_by("segment_order"))
        self.assertEqual([s.has_separator for s in segments], [True, False])
        self.assertEqual((segments[0].bbox_x, segments[0].bbox_w), (150, 151))

    def test_renumbering_fills_what_detection_left_null(self):
        """And it numbers from the run's seed, not from what the engine claimed.

        The fixture's segments say ``sura_number: 2``; the run says start at 1:1.
        The walk follows the run — a sura header sitting where the count is
        already aya 1 does not advance, because that is where the sura begins.
        """
        page = self._write(_coord_page())
        coordinates.renumber_mushaf(self.mushaf)
        page.refresh_from_db()
        self.assertEqual(set(page.lines.values_list("sura_id", flat=True)), {1})
        segments = page.lines.get(line_number=3).segments.order_by("segment_order")
        self.assertEqual([s.aya_number for s in segments], [1, 2])

    def test_the_seed_decides_the_sura(self):
        self.run.settings = {"start_sura": 2, "start_aya": 1}
        self.run.save(update_fields=["settings"])
        page = self._write(_coord_page())
        coordinates.renumber_mushaf(self.mushaf)
        page.refresh_from_db()
        self.assertEqual(set(page.lines.values_list("sura_id", flat=True)), {2})

    def test_reprocess_replaces_rows(self):
        self._write(_coord_page())
        page = self._write(
            {
                "crop_box": {"x": 0, "y": 0, "w": 100, "h": 100},
                "lines": [
                    {
                        "line_number": 1,
                        "type": "sura_header",
                        "sura_number": 1,
                        "line_bbox": {"x": 1, "y": 1, "w": 1, "h": 1},
                    }
                ],
            }
        )
        self.assertEqual(page.lines.count(), 1)
        self.assertEqual(Line.objects.filter(page=page).count(), 1)
        self.assertEqual(Segment.objects.filter(line__page=page).count(), 0)

    def test_more_lines_do_not_take_more_statements(self):
        """Through the tunnel of a container every statement costs about 28 ms."""
        text_line = _coord_page()["lines"][2]
        short, long = (
            {"lines": [{**text_line, "line_number": number} for number in range(1, count + 1)]} for count in (2, 15)
        )
        self._write(short)
        statements = []
        for coord_page in (short, long, long):
            with CaptureQueriesContext(connection) as captured:
                page = self._write(coord_page)
            statements.append(len(captured))
        self.assertEqual(len(set(statements)), 1, statements)
        self.assertEqual((page.lines.count(), Segment.objects.filter(line__page=page).count()), (15, 30))


class LineBandTests(SimpleTestCase):
    def test_taking_the_padding_off_gives_the_band_back(self):
        self.assertEqual(coordinates.find_band_from_padding(92, 56, 8), (100, 40))

    def test_negative_padding_gives_back_what_it_took(self):
        self.assertEqual(coordinates.find_band_from_padding(104, 32, -4), (100, 40))

    def test_no_padding_or_too_much_leaves_the_cut(self):
        self.assertEqual(coordinates.find_band_from_padding(92, 56, None), (92, 56))
        self.assertEqual(coordinates.find_band_from_padding(92, 56, 0), (92, 56))
        self.assertEqual(coordinates.find_band_from_padding(92, 16, 8), (92, 16))

    def test_headers_take_their_own_padding_once_the_page_recorded_it(self):
        self.assertEqual(coordinates.find_padding_of_line("sura_header", 10, 4), 4)
        self.assertEqual(coordinates.find_padding_of_line("sura_header", 10, None), 10)
        self.assertEqual(coordinates.find_padding_of_line("text", 10, 4), 10)

    def test_a_line_without_a_band_has_its_cut_for_one(self):
        line = Line(bbox_y=92, bbox_h=56)
        self.assertEqual(coordinates.find_line_band(line), (92, 56))
        line.band_y, line.band_h = 100, 40
        self.assertEqual(coordinates.find_line_band(line), (100, 40))
