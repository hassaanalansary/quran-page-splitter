"""Make the first export copy of every published mushaf that has none.

The gallery downloads finished copies only. A mushaf that was published before there were
copies has nothing to download until its owner exports it, or this command does. It is
needed once, after the deploy that brought the copies, and is safe to run again: a mushaf
that has a copy is passed over.

Each copy is made with the settings its owner saved, of its reviewed pages, or of every
processed one where none is reviewed. The line images the viewer shows are not touched.

    python manage.py make_missing_exports --dry-run
    python manage.py make_missing_exports
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from ninja.errors import HttpError

from api.models import Mushaf, VisibilityChoices
from api.services.jobs.kinds.line_export import list_page_numbers_to_export, start_line_export_job
from api.services.jobs.queries import list_active_exports_of_mushaf


class Command(BaseCommand):
    help = "Queue an export for every published mushaf that has no export copy."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Say what would be exported, and queue nothing.")
        parser.add_argument(
            "--inline",
            action="store_true",
            help="Export here, one mushaf after another, instead of queuing jobs for the worker.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        mushafs = Mushaf.objects.filter(visibility=VisibilityChoices.PUBLISHED, exports__isnull=True)
        started = 0
        for mushaf in mushafs.order_by("published_at"):
            if list_active_exports_of_mushaf(mushaf.id):
                self.stdout.write(f"{mushaf.name}: an export is already running.")
                continue
            reviewed_only = bool(list_page_numbers_to_export(mushaf, reviewed_only=True))
            pages = list_page_numbers_to_export(mushaf, reviewed_only=reviewed_only)
            if not pages:
                self.stdout.write(f"{mushaf.name}: no processed pages, nothing to export.")
                continue
            self.stdout.write(f"{mushaf.name}: {len(pages)} pages, {mushaf.line_png_size}, {mushaf.line_png_dpi} DPI.")
            if options["dry_run"]:
                continue
            try:
                job = start_line_export_job(
                    mushaf,
                    reviewed_only=reviewed_only,
                    store_line_images=False,
                    job_runner="inline" if options["inline"] else None,
                )
            except HttpError as refused:
                # The queue is full, or the mushaf is being processed: run it again later.
                self.stderr.write(self.style.WARNING(f"  not started: {refused}"))
                continue
            started += 1
            self.stdout.write(f"  {job.state}")
        self.stdout.write(self.style.SUCCESS(f"{started} export(s) started."))
