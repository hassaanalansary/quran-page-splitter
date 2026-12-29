"""Draw the page images that are missing, of every PDF in use.

A new PDF is drawn after its upload. This is for the PDFs from before page images were kept
(``KEEP_PAGE_IMAGES``), and for after the files moved to another storage, as the images don't
move with them. Without it nothing breaks: a page is drawn when somebody first opens it.

It draws here, one page after another, at about a second a page. It may be stopped at any
time, and then goes on from there.

    python manage.py draw_page_images --dry-run
    python manage.py draw_page_images
    python manage.py draw_page_images --mushaf <id>
"""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from api.models import Mushaf
from api.services.page_images.drawing import claim_drawing, draw_until_done, reopen_drawing
from api.services.page_images.kept_images import forget_missing_images, list_drawn_pages
from api.services.page_images.source_pdfs import find_source_pdf_of_mushaf


class Command(BaseCommand):
    help = "Draw and keep the page images that are missing."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Say how many pages are missing, and draw none.")
        parser.add_argument("--mushaf", help="Only the PDF of this mushaf, by its id.")

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.KEEP_PAGE_IMAGES:
            raise CommandError("KEEP_PAGE_IMAGES is off: there is nowhere to keep the images.")
        # One mushaf for each PDF. The oldest, so that the order is the same each time.
        mushafs = Mushaf.objects.exclude(pdf_file="").order_by("pdf_sha256", "created_at").distinct("pdf_sha256")
        if options["mushaf"]:
            mushafs = mushafs.filter(pk=options["mushaf"])
        for mushaf in mushafs:
            self.draw_pages_of(mushaf, is_dry_run=options["dry_run"])

    def draw_pages_of(self, mushaf: Mushaf, *, is_dry_run: bool) -> None:
        try:
            source_pdf = find_source_pdf_of_mushaf(mushaf)
        except FileNotFoundError:
            self.stderr.write(self.style.WARNING(f"{mushaf.name}: its PDF is not in the storage."))
            return
        if not is_dry_run:
            forget_missing_images(source_pdf)
        missing = mushaf.pdf_page_count - len(list_drawn_pages(source_pdf))
        self.stdout.write(f"{mushaf.name}: {missing} of {mushaf.pdf_page_count} pages are missing.")
        if is_dry_run or not missing:
            return
        reopen_drawing(source_pdf)
        drawing_id = claim_drawing(source_pdf)
        if drawing_id is not None:
            draw_until_done(source_pdf.pk, drawing_id)
        self.stdout.write(self.style.SUCCESS(f"  {len(list_drawn_pages(source_pdf))} are drawn now."))
