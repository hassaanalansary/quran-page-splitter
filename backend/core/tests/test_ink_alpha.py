"""Line images as ink strength per pixel: measuring a page's black, coverage, scaling,
and the PNGs written. No database, no PDF."""

import io
from unittest import TestCase

import numpy as np
from PIL import Image

from core.imaging.ink_alpha import (
    MAX_INK_BLACK,
    encode_colour_png,
    encode_ink_alpha_png,
    find_ink_coverage,
    is_ink_alpha_png,
    measure_ink_black,
    scale_colour_image,
    scale_coordinate,
    scale_coverage,
    scale_label_map,
    scale_size,
)


def make_line(ink: int, *, size: tuple[int, int] = (60, 20)) -> Image.Image:
    """A transparent line image with one bar of ``ink`` grey across its middle, the way
    ``make_transparent`` leaves a line: paper transparent, ink opaque."""
    width, height = size
    pixels = np.full((height, width, 4), 255, dtype=np.uint8)
    pixels[..., 3] = 0
    pixels[5:15, 5:55] = (ink, ink, ink, 255)
    return Image.fromarray(pixels, "RGBA")


def decode(data: bytes) -> tuple[Image.Image, np.ndarray]:
    image = Image.open(io.BytesIO(data))
    return image, np.asarray(image.convert("RGBA"))


class MeasureInkBlackTests(TestCase):
    def test_a_page_printed_in_grey_measures_its_grey(self):
        self.assertEqual(measure_ink_black([make_line(32), make_line(32)]), 32)

    def test_a_page_without_ink_is_pure_black(self):
        self.assertEqual(measure_ink_black([]), 0)
        self.assertEqual(measure_ink_black([make_line(255)]), 0)

    def test_a_few_darker_pixels_do_not_set_the_black(self):
        line = np.array(make_line(40))
        line[5, 5:8] = (0, 0, 0, 255)  # 3 of 500 ink pixels
        self.assertEqual(measure_ink_black([Image.fromarray(line, "RGBA")]), 40)

    def test_a_faint_page_is_capped(self):
        self.assertEqual(measure_ink_black([make_line(180)]), MAX_INK_BLACK)


class FindInkCoverageTests(TestCase):
    def test_the_page_black_is_solid_and_paper_is_empty(self):
        coverage = find_ink_coverage(make_line(32), 32)
        self.assertEqual((coverage[10, 10], coverage[0, 0]), (255, 0))

    def test_with_pure_black_a_grey_print_would_stay_faded(self):
        # 84%: why the page's own black is measured.
        self.assertEqual(find_ink_coverage(make_line(32), 0)[10, 10], 214)

    def test_greys_between_share_the_ink_out(self):
        self.assertEqual(find_ink_coverage(make_line(100), 0)[10, 10], 128)

    def test_a_transparent_pixel_holds_no_ink_whatever_its_colour(self):
        line = np.array(make_line(0))
        line[10, 10, 3] = 0  # erased: the colour stays, the alpha goes
        self.assertEqual(find_ink_coverage(Image.fromarray(line, "RGBA"), 0)[10, 10], 0)


class ScaleTests(TestCase):
    def test_positions_round_half_up_on_both_sides_of_zero(self):
        self.assertEqual([scale_coordinate(v, 200) for v in (0, 1, 2, 3, -1, -2, -3)], [0, 1, 1, 2, -1, -1, -2])
        self.assertEqual(scale_coordinate(1485, 300), 1485)

    def test_a_size_never_drops_below_a_pixel(self):
        self.assertEqual(scale_size((1485, 61), 200), (990, 41))
        self.assertEqual(scale_size((1, 1), 150), (1, 1))

    def test_coverage_is_averaged_by_area(self):
        coverage = np.zeros((2, 4), dtype=np.uint8)
        coverage[:, :2] = 255
        self.assertEqual(scale_coverage(coverage, (2, 1)).tolist(), [[255, 0]])
        self.assertEqual(scale_coverage(coverage, (1, 1)).tolist(), [[128]])

    def test_a_colour_edge_does_not_take_the_colour_of_the_transparency_beside_it(self):
        pixels = np.zeros((1, 2, 4), dtype=np.uint8)
        pixels[0, 0] = (200, 100, 0, 255)
        pixels[0, 1] = (255, 255, 255, 0)  # transparent white
        red, green, _, alpha = np.asarray(scale_colour_image(Image.fromarray(pixels, "RGBA"), (1, 1)))[0, 0]
        # Un-premultiplying rounds by a unit; averaged with the white it hides, red would be 228.
        self.assertAlmostEqual(int(red), 200, delta=1)
        self.assertAlmostEqual(int(green), 100, delta=1)
        self.assertEqual(alpha, 128)

    def test_an_id_map_takes_the_id_under_each_pixel_never_a_blend(self):
        labels = np.array([[1, 1, 7, 7], [1, 1, 7, 7]], dtype=np.int32)
        self.assertEqual(scale_label_map(labels, (2, 1)).tolist(), [[1, 7]])
        self.assertTrue(set(np.unique(scale_label_map(labels, (3, 2)))) <= {1, 7})


class EncodeTests(TestCase):
    def test_ink_as_alpha_is_one_byte_a_pixel_of_black_ink(self):
        coverage = np.arange(256, dtype=np.uint8).reshape(16, 16)
        image, pixels = decode(encode_ink_alpha_png(coverage))
        self.assertEqual(image.mode, "P")
        self.assertTrue(is_ink_alpha_png(image))
        self.assertTrue((pixels[..., 3] == coverage).all())
        self.assertFalse(pixels[..., :3].any())

    def test_a_colour_image_of_few_colours_is_an_exact_palette(self):
        pixels = np.zeros((10, 10, 4), dtype=np.uint8)
        pixels[..., :3] = 250  # hidden under transparency
        pixels[2:6, 2:6] = (220, 120, 30, 255)
        pixels[7, :] = (10, 10, 10, 128)
        image, written = decode(encode_colour_png(Image.fromarray(pixels, "RGBA")))
        expected = pixels.copy()
        expected[expected[..., 3] == 0] = 0
        self.assertEqual(image.mode, "P")
        self.assertFalse(is_ink_alpha_png(image))
        self.assertTrue((written == expected).all())

    def test_a_colour_image_of_many_colours_stays_rgba(self):
        pixels = np.random.default_rng(1).integers(0, 256, (20, 20, 4), dtype=np.uint8)
        pixels[..., 3] = 255
        image, written = decode(encode_colour_png(Image.fromarray(pixels, "RGBA")))
        self.assertEqual(image.mode, "RGBA")
        self.assertTrue((written == pixels).all())
