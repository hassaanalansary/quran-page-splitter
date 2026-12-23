"""A mushaf's exports as the API returns them: the copies there are, the exports running,
and how the last one ended."""

from __future__ import annotations

from typing import Any

from django.conf import settings

from api.models import Mushaf, MushafExport, Page, ProcessJob, ProcessJobKindChoices
from api.services.exports.copies import list_export_copies
from api.services.exports.source_version import read_recent_source_version
from api.services.jobs.queries import find_latest_job_of_mushaf, list_active_exports_of_mushaf
from api.services.jobs.queue import count_jobs_ahead_in_queue


def describe_exports_of_mushaf(mushaf: Mushaf) -> dict[str, Any]:
    copies = list_export_copies(mushaf)
    # Read only when there is a copy to compare it with: it walks the whole mushaf.
    current_version = read_recent_source_version(mushaf) if copies else ""
    latest = find_latest_job_of_mushaf(mushaf.id, kind=ProcessJobKindChoices.LINE_EXPORT)
    return {
        "copies": [serialize_export_copy(copy, current_version) for copy in copies],
        "running": [serialize_export_job(job) for job in list_active_exports_of_mushaf(mushaf.id)],
        "latest": serialize_export_job(latest) if latest is not None else None,
    }


def describe_exports_for_visitor(mushaf: Mushaf) -> dict[str, Any]:
    """The same, for the gallery, with whether a visitor may make the first copy."""
    exports = describe_exports_of_mushaf(mushaf)
    return {
        **exports,
        "visitor_can_export": bool(
            settings.MAX_VISITOR_EXPORTS
            and not exports["copies"]
            and not exports["running"]
            and Page.objects.filter(mushaf=mushaf, reviewed=True).exists()
        ),
    }


def serialize_export_copy(copy: MushafExport, current_version: str) -> dict[str, Any]:
    return {
        "id": copy.id,
        "line_png_size": copy.line_png_size,
        "line_png_dpi": copy.line_png_dpi,
        "page_count": copy.page_count,
        "exported_at": copy.exported_at,
        "is_outdated": copy.source_version != current_version,
        "lines_zip_url": copy.lines_zip.url,
        "lines_zip_bytes": copy.lines_zip_bytes,
        "data_zip_url": copy.data_zip.url,
        "data_zip_bytes": copy.data_zip_bytes,
    }


def serialize_export_job(job: ProcessJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "state": job.state,
        "phase": job.phase,
        "queue_position": count_jobs_ahead_in_queue(job),
        "line_png_size": job.params["line_png_size"],
        "line_png_dpi": job.params["line_png_dpi"],
        "total": job.total,
        "pages_saved": job.pages_saved,
        "stopped_on_page": job.stopped_on_page,
        "cancel_requested": job.cancel_requested,
        "requested_at": job.requested_at,
        "run_started_at": job.run_started_at,
        "ended_at": job.ended_at,
    }
