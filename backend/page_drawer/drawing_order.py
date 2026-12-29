"""Which page is drawn next."""

from __future__ import annotations

from collections.abc import Collection

#: The setup page opens at the first pages and then goes to the last ones, to mark where
#: the Quran starts and ends. So both ends are drawn before the middle.
PAGES_DRAWN_FIRST_AT_EACH_END = 10


def order_pages_to_draw(page_count: int, drawn_pages: Collection[int] = ()) -> list[int]:
    """The PDF's pages, counted from 1: the first ten, the last ten, then the rest in
    order. Without the pages that are drawn already."""
    pages = range(1, page_count + 1)
    first_pages = pages[:PAGES_DRAWN_FIRST_AT_EACH_END]
    last_pages = pages[-PAGES_DRAWN_FIRST_AT_EACH_END:]
    # A dict keeps the order and drops repeats: in a short PDF the two ends overlap.
    ordered_pages = dict.fromkeys([*first_pages, *last_pages, *pages])
    return [page for page in ordered_pages if page not in drawn_pages]
