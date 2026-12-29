"""The line images the viewer and Finalize show: one PNG file per line, its path on the
line's row.

They are the owner's latest export, page by page, always written at 300 DPI
(``settings.STORED_LINE_PNG_DPI``), whatever resolution the export's own files have.
Finalize exports one page here, in the request. The owner's whole-mushaf export job
stores its pages' images through ``store_line_pngs`` as it goes. A visitor's export
stores none.
"""

from __future__ import annotations

import uuid

from django.utils import timezone

from accounts.models import User
from api.models import ActivityTypeChoices, Line, Page
from api.services import activity
from api.services import mushaf as mushaf_service
from api.services.exports.render_page import RenderedLine, cut_page_lines, encode_page_lines
from api.services.exports.settings import STORED_LINE_PNG_DPI
from api.services.files.stored_files import get_file_storage, name_file_of_field, save_stored_files
from api.services.media_urls import build_versioned_media_url


def export_lines(*, user: User, mushaf_id: uuid.UUID, page_number: int) -> dict:
    """Cut one page's line images at the size saved on the mushaf, and store them."""
    mushaf = mushaf_service.get_mushaf(mushaf_id, user=user)
    page = mushaf_service.get_page(mushaf, page_number, message="page_no_export")
    rendered = encode_page_lines(cut_page_lines(mushaf, page, mushaf.line_png_size), STORED_LINE_PNG_DPI)
    store_line_pngs(page, rendered)
    activity.emit(
        mushaf,
        ActivityTypeChoices.LINES_EXPORTED,
        {"page_number": page_number, "exported": len(rendered)},
        actor=user,
    )
    return {
        "page_number": page_number,
        "exported": len(rendered),
        "lines": [
            {
                "line_number": item.line.line_number,
                "line_png": build_versioned_media_url(item.line.line_png.name, item.line.updated_at),
            }
            for item in rendered
        ],
    }


def store_line_pngs(page: Page, rendered: list[RenderedLine]) -> None:
    """Save each line's PNG file and its path. The ``line`` of each item is kept in step.
    ``rendered`` is the page written at ``STORED_LINE_PNG_DPI``: what reads these files
    takes that for granted (``settings.read_settings_of_stored_line_pngs``).

    The row is written with an ``UPDATE``, never ``line.save()``. An export job runs for
    minutes, and detection may delete the page's lines under it: ``save()`` would then
    insert the deleted line again, while an ``UPDATE`` finds no row and changes nothing.
    """
    files: list[tuple[str, bytes]] = []
    replaced: list[str] = []
    for item in rendered:
        line = item.line
        # Priming the FK cache keeps models.line_png_path from re-querying the page
        # (and through it the mushaf) once per line.
        line.page = page
        previous = line.line_png.name
        name = name_file_of_field(line.line_png, f"page-{page.page_number:04d}/line-{line.line_number:02d}.png")
        files.append((name, item.png))
        # The storage saves over a name already taken, so a re-export replaces the file
        # in place. A row still pointing at a name from an older media layout would
        # leave that file behind, so it goes once the rows point at the new ones.
        if previous and previous != name:
            replaced.append(previous)
    save_stored_files(files)
    for item in rendered:
        line = item.line
        line.line_png_trim_top, line.line_png_trim_bottom = item.trim_top, item.trim_bottom
        # Moved on by hand, as UPDATE does not: it is the version in the image's URL.
        line.updated_at = timezone.now()
        Line.objects.filter(pk=line.pk).update(
            line_png=line.line_png.name,
            line_png_trim_top=line.line_png_trim_top,
            line_png_trim_bottom=line.line_png_trim_bottom,
            updated_at=line.updated_at,
        )
    if replaced:
        get_file_storage().delete_files(replaced)
