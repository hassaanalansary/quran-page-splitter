"""The rules that refuse an export before it exists.

============================================  ===============================  ==========
Rule                                          Setting                          Refused as
============================================  ===============================  ==========
Not while detection rewrites the mushaf       none                             409
An owner's exports at once                    ``MAX_ACTIVE_EXPORTS_PER_USER``  429
Visitors may export at all                    ``MAX_VISITOR_EXPORTS`` not 0    403
A visitor makes no copy that there is         none                             409
All visitors' exports at once                 ``MAX_VISITOR_EXPORTS``          429
============================================  ===============================  ==========

``admission.refuse_if_queue_is_full`` holds for an export too.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db.models import QuerySet
from ninja.errors import HttpError

from accounts.models import User
from api import i18n
from api.models import MushafExport, ProcessJob, ProcessJobKindChoices
from api.services.exports.settings import ExportSettings
from api.services.jobs.queries import find_active_job_of_mushaf, list_active_exports_of_mushaf
from api.services.jobs.states import TERMINAL_STATES


def refuse_export_while_detection_runs(mushaf_id: uuid.UUID) -> None:
    """409 while the mushaf's pages are being detected: their lines are being replaced."""
    if find_active_job_of_mushaf(mushaf_id, kind=ProcessJobKindChoices.DETECTION) is not None:
        raise HttpError(409, i18n.t("export_while_processing"))


def refuse_if_user_has_too_many_exports(user: User | None) -> None:
    """429 if this user already has ``MAX_ACTIVE_EXPORTS_PER_USER`` exports of their own
    mushafs queued or running. What they asked for as a gallery visitor is not counted."""
    limit = settings.MAX_ACTIVE_EXPORTS_PER_USER
    if user is None or not limit:
        return
    if list_active_exports(for_visitor=False).filter(requested_by=user).count() >= limit:
        raise HttpError(429, i18n.t("too_many_exports_for_user", count=limit))


def refuse_visitor_export(mushaf_id: uuid.UUID, export_settings: ExportSettings) -> None:
    """Every rule a gallery visitor's export must pass, on top of detection's and the
    queue's. A visitor makes a copy only in settings that have none, and never replaces
    one, however old: that is the owner's call. So the visitors of a mushaf can make no
    more copies than there are settings to choose from, and cannot run up the bill."""
    if not settings.MAX_VISITOR_EXPORTS:
        raise HttpError(403, i18n.t("visitor_exports_off"))
    size, dpi = export_settings.line_png_size, export_settings.line_png_dpi
    if MushafExport.objects.filter(mushaf_id=mushaf_id, line_png_size=size, line_png_dpi=dpi).exists():
        raise HttpError(409, i18n.t("export_copy_exists"))
    # The owner's: a visitor's own for the same settings is shared, not refused.
    if any(
        (job.params["line_png_size"], job.params["line_png_dpi"]) == (size, dpi)
        for job in list_active_exports_of_mushaf(mushaf_id)
    ):
        raise HttpError(409, i18n.t("export_already_running"))
    if list_active_exports(for_visitor=True).count() >= settings.MAX_VISITOR_EXPORTS:
        raise HttpError(429, i18n.t("too_many_visitor_exports"))


def list_active_exports(*, for_visitor: bool) -> QuerySet[ProcessJob]:
    """Every export queued or running, on any mushaf: visitors', or owners'."""
    return ProcessJob.objects.filter(kind=ProcessJobKindChoices.LINE_EXPORT, params__for_visitor=for_visitor).exclude(
        state__in=TERMINAL_STATES
    )
