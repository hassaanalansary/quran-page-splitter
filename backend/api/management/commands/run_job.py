"""Run one queued job in this process, then exit. It is what a job's container does.

The container's start script calls it (``compose/production/django/start-container-job``).
A job that is no longer queued is left alone.

    python manage.py run_job 0b1f2a3c-…
"""

import uuid
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from api.services.jobs.container_run import run_job_of_container


class Command(BaseCommand):
    help = "Run one queued job in this process, as its Cloudflare Container does."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("job_id", type=uuid.UUID, help="The id of the job's row (ProcessJob).")

    def handle(self, *args: Any, **options: Any) -> None:
        run_job_of_container(options["job_id"])
