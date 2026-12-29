"""Copy the app's files to R2, or back to the media folder.

For the move described in DEPLOY.md: run it before ``FILES_IN_R2`` changes, while the app
works, and once more right after, for the files that were written in between. It passes
over what is there already, and deletes nothing.

    python manage.py copy_files --to r2 --dry-run
    python manage.py copy_files --to r2
    python manage.py copy_files --to disk
"""

import time
from typing import Any, cast

from django.conf import settings
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.template.defaultfilters import filesizeformat

from api.services.files.copy_files import copy_files, list_files_to_copy
from config.storages.file_storage import FileStorage

SECONDS_BETWEEN_REPORTS = 5


class Command(BaseCommand):
    help = "Copy the app's files from the media folder to R2, or back."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--to", choices=["r2", "disk"], required=True, help="Where the files go.")
        parser.add_argument("--dry-run", action="store_true", help="Say what would be copied, and copy nothing.")

    def handle(self, *args: Any, **options: Any) -> None:
        if "r2" not in settings.STORAGES:
            raise CommandError("R2_BUCKET_NAME and the other R2_... settings are not set.")
        source = cast(FileStorage, storages["disk" if options["to"] == "r2" else "r2"])
        target = cast(FileStorage, storages[options["to"]])

        files = list_files_to_copy(source, target)
        total_bytes = sum(file.size for file in files)
        self.stdout.write(f"{len(files)} files to copy, {filesizeformat(total_bytes)}.")
        if options["dry_run"] or not files:
            return

        copied_bytes = failed = 0
        reported_at = time.monotonic()
        for count, (file, is_copied) in enumerate(copy_files(files, source, target), start=1):
            copied_bytes += file.size
            failed += not is_copied
            if time.monotonic() - reported_at >= SECONDS_BETWEEN_REPORTS:
                reported_at = time.monotonic()
                self.stdout.write(f"  {count} of {len(files)}, {filesizeformat(copied_bytes)}")
        if failed:
            raise CommandError(f"{failed} files were not copied (see the messages above). Run it again.")
        self.stdout.write(self.style.SUCCESS("Every file is there."))
