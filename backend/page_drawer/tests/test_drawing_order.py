from unittest import TestCase

from page_drawer.drawing_order import order_pages_to_draw


class DrawingOrderTests(TestCase):
    def test_both_ends_come_before_the_middle(self):
        pages = order_pages_to_draw(604)
        self.assertEqual(pages[:10], list(range(1, 11)))
        self.assertEqual(pages[10:20], list(range(595, 605)))
        self.assertEqual(pages[20:], list(range(11, 595)))

    def test_a_short_pdf_has_each_page_once(self):
        self.assertEqual(order_pages_to_draw(12), list(range(1, 13)))
        self.assertEqual(order_pages_to_draw(1), [1])

    def test_drawn_pages_are_left_out(self):
        self.assertEqual(order_pages_to_draw(25, {1, 2, 25, 11}), [*range(3, 11), *range(16, 25), *range(12, 16)])
