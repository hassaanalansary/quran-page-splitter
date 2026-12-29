"""Mushaf and template orchestration — the ORM + wiring layer.

Views call these functions and never touch the ORM directly. Serialization to
plain dicts also lives here so the engine and views stay decoupled from models.
"""

import logging
import uuid

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from accounts.models import User
from api import i18n, validators
from api.models import (
    ActivityTypeChoices,
    IjamModeChoices,
    Line,
    LinePngDpiChoices,
    LinePngSizeChoices,
    LineTypeChoices,
    Mushaf,
    Page,
    Segment,
    Template,
    TemplateTypeChoices,
    VisibilityChoices,
)
from api.services import activity
from api.services.files.local_copies import get_local_path, keep_local_copy
from api.services.files.mushaf_files import is_file_used_by_other_mushafs, list_files_only_of_mushaf
from api.services.files.stored_files import get_file_storage, read_stored_file
from api.services.media_urls import build_media_url, build_versioned_media_url
from api.services.page_images.source_pdfs import delete_row_of_unused_pdf, find_source_pdf_of_mushaf
from core import pdf
from quran.models import Rawi, SuraAyaCount

logger = logging.getLogger(__name__)

# Low-DPI render of the cover page used for list thumbnails.
THUMBNAIL_DPI = 50
#: How many of the latest checked pages must share a padding before it becomes the
#: mushaf's usual one, applied to each page that opens in Finalize with none yet.
USUAL_PADDING_STREAK = 3


def generate_thumbnail(mushaf: Mushaf) -> None:
    """Render the first physical PDF page (the cover) at low DPI as the thumbnail."""
    try:
        png = pdf.render_page(str(get_local_path(mushaf.pdf_file.name)), 1, dpi=THUMBNAIL_DPI)
    except Exception:  # best-effort; a missing thumbnail just falls back to on-demand render
        return
    mushaf.thumbnail.save("thumbnail.png", ContentFile(png), save=True)


# Columns read straight from the DB for serialization. ``processed_page_count``
# is annotated in the same query (no per-row COUNT), so list views avoid N+1.
_MUSHAF_VALUES = (
    "id",
    "name",
    "rawi__name",
    "pdf_page_count",
    "first_quran_pdf_page",
    "last_quran_pdf_page",
    "thumbnail",
    "visibility",
    "created_at",
    "updated_at",
)


def get_mushaf(mushaf_id: uuid.UUID, *, user: User | None, write: bool = True) -> Mushaf:
    """Fetch a mushaf the caller is allowed to touch, or raise 404.

    404 rather than 403 for someone else's private mushaf: a 403 would confirm
    that the id exists, which is exactly what someone probing ids wants to learn.

    Access is: the owner may do anything; anyone at all — signed in or not — may
    *read* a published one. ``user`` is None for anonymous gallery visitors.
    Writes always require ownership, so publishing never hands out an edit path.
    """
    mushaf = get_object_or_404(Mushaf, id=mushaf_id)
    if user is not None and mushaf.owner_id == user.pk:
        return mushaf
    if not write and mushaf.visibility == VisibilityChoices.PUBLISHED:
        return mushaf
    raise HttpError(404, i18n.t("mushaf_not_found"))


def get_page(mushaf: Mushaf, page_number: int, *, message: str = "page_not_found") -> Page:
    """One of a mushaf's pages, or the 404 that says which way it went wrong.

    Two different failures, and telling them apart is the point. ``validate_page_number``
    answers "could this mushaf have a page 500?" — bounds, without reading the table.
    This then answers "has page 3 been processed?" A number can pass the first and fail
    the second on every mushaf that has not been run yet, so a caller wants both and
    wants to know which one bit.

    ``message`` is a key rather than a string because the useful half of the second
    404 is the verb: "no page to export" and "no page to finalize" send a reader
    somewhere different.
    """
    validators.validate_page_number(mushaf, page_number)
    page = Page.objects.filter(mushaf=mushaf, page_number=page_number).first()
    if page is None:
        raise HttpError(404, i18n.t(message, page=page_number))
    return page


def serialize_mushaf_row(row: dict) -> dict:
    """Shape an annotated ``.values()`` row into the API representation."""
    first = row["first_quran_pdf_page"]
    last = row["last_quran_pdf_page"]
    return {
        "id": row["id"],
        "name": row["name"],
        "qiraa": row["rawi__name"],
        "pdf_page_count": row["pdf_page_count"],
        "first_quran_pdf_page": first,
        "last_quran_pdf_page": last,
        "logical_page_count": last - first + 1,
        "processed_page_count": row["processed_page_count"],
        "reviewed_page_count": row["reviewed_page_count"],
        # A new cover is saved over the old one, so the URL carries a version.
        "thumbnail_url": build_versioned_media_url(row["thumbnail"], row["updated_at"]),
        "visibility": row["visibility"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_mushafs(*, user: User, qiraa: str | None = None, pdf_sha256: str | None = None) -> list[dict]:
    """The caller's mushafs, newest first (single query; page counts annotated).

    ``pdf_sha256`` narrows the list to the ones built from one specific PDF —
    what the work-bundle detector asks for. Several rows can share a hash: the
    same file may be registered more than once on purpose (see
    ``create_mushaf``'s ``duplicate_file`` warning), so callers must be ready
    for more than one answer.
    """
    rows = (
        Mushaf.objects.filter(owner=user)
        .annotate(
            processed_page_count=Count("pages"),
            reviewed_page_count=Count("pages", filter=Q(pages__reviewed=True)),
        )
        .values(*_MUSHAF_VALUES, "processed_page_count", "reviewed_page_count")
        .order_by("-created_at")
    )
    if qiraa is not None:
        qiraa = qiraa.strip().lower()
        rows = rows.filter(rawi__name__iexact=qiraa)
    if pdf_sha256:
        rows = rows.filter(pdf_sha256=pdf_sha256)
    return [serialize_mushaf_row(row) for row in rows]


def get_mushaf_dict(mushaf_id: uuid.UUID, *, user: User) -> dict:
    """Serialized single mushaf (404 if missing or not the caller's)."""
    row = (
        Mushaf.objects.filter(id=mushaf_id, owner=user)
        .annotate(
            processed_page_count=Count("pages"),
            reviewed_page_count=Count("pages", filter=Q(pages__reviewed=True)),
        )
        .values(*_MUSHAF_VALUES, "processed_page_count", "reviewed_page_count")
        .first()
    )
    if row is None:
        raise HttpError(404, i18n.t("mushaf_not_found"))
    return serialize_mushaf_row(row)


def get_mushaf_detail(mushaf_id: uuid.UUID, *, user: User) -> dict:
    """Serialized mushaf enriched for the detail page: counting system + source file.

    A superset of ``get_mushaf_dict`` (the lean list shape), kept separate so the
    list endpoint never pays for the counting-system sum or the file stat.
    """
    data = get_mushaf_dict(mushaf_id, user=user)  # 404s if missing or not theirs
    mushaf = Mushaf.objects.select_related("rawi__qiraa__counting_system").get(id=mushaf_id)

    counting_system = None
    system = mushaf.rawi.counting_system if mushaf.rawi else None
    if system is not None:
        total = SuraAyaCount.objects.filter(counting_system=system).aggregate(total=Sum("count"))["total"]
        counting_system = {"name": system.name, "name_arabic": system.name_arabic, "total_ayat": total or 0}

    data["counting_system"] = counting_system
    data["pdf_url"] = build_media_url(mushaf.pdf_file.name)
    data["pdf_file_size"] = find_pdf_size(mushaf)
    data["pdf_original_name"] = mushaf.pdf_original_name
    # So the details page can show the publish control without a second request.
    data["visibility"] = mushaf.visibility
    data["published_at"] = mushaf.published_at
    data["description"] = mushaf.description
    data["line_png_size"] = mushaf.line_png_size
    data["line_png_dpi"] = mushaf.line_png_dpi
    data["finalized_page_count"] = mushaf.pages.filter(lines_finalized=True).count()
    data["usual_line_padding"] = find_usual_line_padding(mushaf)
    data["usual_sura_header"] = find_usual_sura_header_edits(mushaf)
    data["ijam_mode"] = mushaf.ijam_mode
    return data


def find_pdf_size(mushaf: Mushaf) -> int:
    """In bytes, from the PDF's row: asking the storage would be a request to R2 each time.
    0 for a mushaf whose PDF is gone."""
    try:
        return find_source_pdf_of_mushaf(mushaf).size_bytes
    except FileNotFoundError:
        return 0


def find_usual_line_padding(mushaf: Mushaf) -> int | None:
    """The padding the latest checked pages agree on, for a page that has none yet.

    The last ``USUAL_PADDING_STREAK`` pages marked checked in Finalize, by when they
    were last saved: when all of them were given the same padding, that is this
    mushaf's usual one. Otherwise there is none, and a new page opens as it was cut.
    """
    latest = list(
        mushaf.pages.filter(lines_finalized=True, line_padding__isnull=False)
        .order_by("-updated_at")
        .values_list("line_padding", flat=True)[:USUAL_PADDING_STREAK]
    )
    if len(latest) == USUAL_PADDING_STREAK and len(set(latest)) == 1:
        return latest[0]
    return None


def find_usual_sura_header_edits(mushaf: Mushaf) -> dict | None:
    """How the latest checked pages finished their sura headers, for a new page's.

    The last ``USUAL_PADDING_STREAK`` checked pages that recorded a header padding,
    by when they were last saved. ``padding`` is the one they all gave their headers,
    and ``erase_edge_ink`` whether every header on each of them had its edge ink
    erased — each None when those pages differ on it. None until there are that many.
    """
    kept_edge_ink = Line.objects.filter(page=OuterRef("pk"), type=LineTypeChoices.SURA_HEADER, erase_edge_ink=False)
    latest = list(
        mushaf.pages.filter(lines_finalized=True, sura_header_padding__isnull=False)
        .annotate(kept_header_edge_ink=Exists(kept_edge_ink))
        .order_by("-updated_at")
        .values_list("sura_header_padding", "kept_header_edge_ink")[:USUAL_PADDING_STREAK]
    )
    if len(latest) < USUAL_PADDING_STREAK:
        return None
    paddings = {padding for padding, _kept in latest}
    erased = {not kept for _padding, kept in latest}
    return {
        "padding": paddings.pop() if len(paddings) == 1 else None,
        "erase_edge_ink": erased.pop() if len(erased) == 1 else None,
    }


def regenerate_thumbnail(mushaf_id: uuid.UUID, *, user: User) -> dict:
    """Re-render the cover thumbnail from physical page 1; returns the detail dict."""
    mushaf = get_mushaf(mushaf_id, user=user)
    previous = mushaf.thumbnail.name
    generate_thumbnail(mushaf)
    # Saved over the old one, unless that is from before mushafs had folders of their own.
    if (
        previous
        and previous != mushaf.thumbnail.name
        and not is_file_used_by_other_mushafs(mushaf, "thumbnail", previous)
    ):
        get_file_storage().delete(previous)
    return get_mushaf_detail(mushaf.id, user=user)


def mushaf_stats(mushaf_id: uuid.UUID, *, user: User | None) -> dict:
    """Aggregate detection counts across all of a mushaf's processed pages.

    Feeds the detail page's stat strips (ayat / lines / segments / exported PNGs).
    ``ayat_found`` counts segments that close an aya (i.e. carry a separator).
    """
    mushaf = get_mushaf(mushaf_id, user=user, write=False)  # 404s if missing
    lines = Line.objects.filter(page__mushaf=mushaf)
    segments = Segment.objects.filter(line__page__mushaf=mushaf)
    line_counts = lines.aggregate(
        lines_cut=Count("id"),
        sura_headers=Count("id", filter=Q(type=LineTypeChoices.SURA_HEADER)),
        besmella_lines=Count("id", filter=Q(type=LineTypeChoices.BESMELLA)),
        exported_pngs=Count("id", filter=Q(line_png__isnull=False) & ~Q(line_png="")),
    )
    seg_counts = segments.aggregate(
        segments=Count("id"),
        ayat_found=Count("id", filter=Q(has_separator=True)),
    )
    return {**line_counts, **seg_counts}


def find_mushaf_with_same_pdf(sha: str) -> Mushaf | None:
    """An existing mushaf whose stored files this upload can point at instead of
    writing its own copy, or ``None`` if there is no usable one.

    Uploads are named by content hash, so a row with the same ``pdf_sha256``
    already has these exact bytes on disk. Storage is checked rather than
    trusted: a row can outlive its file (a hand-cleaned media dir, a half-done
    storage migration), and pointing a new mushaf at a missing file would break
    it on the first render.
    """
    twins = Mushaf.objects.filter(pdf_sha256=sha).exclude(pdf_file="").order_by("created_at")
    for twin in twins.iterator():
        name = twin.pdf_file.name
        if name and twin.pdf_file.storage.exists(name):
            return twin
    return None


def copy_thumbnail(source: Mushaf | None, target: Mushaf) -> bool:
    """Copy ``source``'s cover into ``target``'s own directory. False if there is none.

    A few KB, so unlike the PDF this is copied outright rather than shared —
    which is what lets ``mushafs/<id>/`` hold everything that mushaf owns.
    """
    png = read_stored_file(source.thumbnail.name) if source is not None and source.thumbnail else None
    if png is None:
        return False  # a missing cover just means a fresh one is rendered
    target.thumbnail.save("thumbnail.png", ContentFile(png), save=True)
    return True


def create_mushaf(
    *,
    owner: User,
    pdf_file: UploadedFile,
    name: str,
    qiraa: str | None,
    first_quran_pdf_page: int,
    last_quran_pdf_page: int | None,
) -> dict:
    """Store a PDF mushaf, compute its hash + page count, and create the record.

    ``name`` is unique per owner (409 on conflict) — two people may each have
    their own "مصحف المدينة". An identical file uploaded under a different name
    is allowed, flagged via ``warnings.duplicate_file``, and **costs no storage**:
    the new row is pointed at the bytes already held rather than storing a second
    copy of a ~150 MB scan. See ``find_mushaf_with_same_pdf``.
    """
    if Mushaf.objects.filter(owner=owner, name=name).exists():
        raise HttpError(409, i18n.t("mushaf_name_exists", name=name))

    data = pdf_file.read()
    sha = pdf.sha256_of(data)
    count = pdf.page_count(data)
    last = last_quran_pdf_page or count
    validators.validate_pdf_bounds(first_quran_pdf_page, last, count)

    rawi = Rawi.objects.filter(name=qiraa).first() if qiraa else None
    duplicate_file = Mushaf.objects.filter(pdf_sha256=sha).exists()
    twin = find_mushaf_with_same_pdf(sha) if duplicate_file else None

    mushaf = Mushaf(
        owner=owner,
        name=name,
        rawi=rawi,
        pdf_original_name=pdf_file.name or "",
        pdf_sha256=sha,
        pdf_page_count=count,
        first_quran_pdf_page=first_quran_pdf_page,
        last_quran_pdf_page=last,
    )
    if twin is not None:
        # Assigning the *path* instead of calling .save() is what makes this
        # free — the same move services/cloning.py uses to duplicate a mushaf,
        # and what services/files/mushaf_files.py looks for before a PDF is deleted.
        #
        # Two identical uploads racing here both miss and both write the same
        # name, the second replacing the first with the same bytes. At worst the
        # first one's thumbnail render reads a half-written file and fails, which
        # is best-effort anyway, so locking every upload would not be worth it.
        mushaf.pdf_file.name = twin.pdf_file.name
    else:
        mushaf.pdf_file.save(f"{sha}.pdf", ContentFile(data), save=False)
        # It is drawn from next, for the cover.
        keep_local_copy(mushaf.pdf_file.name, data)
    mushaf.save()

    # The cover renders from physical page 1, so identical bytes give an
    # identical thumbnail — copying the twin's bytes skips a whole PDF render.
    # Copied rather than shared by path: thumbnails live inside the mushaf's own
    # directory now, so each row needs its own (they are a few KB).
    if not copy_thumbnail(twin, mushaf):
        generate_thumbnail(mushaf)
    activity.emit(
        mushaf,
        ActivityTypeChoices.MUSHAF_CREATED,
        {"pdf_original_name": mushaf.pdf_original_name},
        actor=owner,
    )

    return {
        "mushaf": get_mushaf_dict(mushaf.id, user=owner),
        "warnings": {"duplicate_file": duplicate_file},
    }


def update_mushaf(mushaf_id: uuid.UUID, fields: dict, *, user: User) -> dict:
    """Patch a mushaf's name / qiraa / Quran-page bounds (only the given fields).

    ``fields`` holds just the keys the client sent (PATCH semantics), so an
    explicit ``{"qiraa": None}`` clears the link while an absent key leaves it
    untouched. Name uniqueness is re-checked (409). Bounds may only change while
    the mushaf is unprocessed — shifting first/last would desync the
    logical->physical mapping of stored pages (revert = reprocess).
    """
    mushaf = get_mushaf(mushaf_id, user=user)

    if "name" in fields:
        name = fields["name"]
        if Mushaf.objects.filter(owner=user, name=name).exclude(id=mushaf.id).exists():
            raise HttpError(409, i18n.t("mushaf_name_exists", name=name))
        mushaf.name = name

    if "qiraa" in fields:
        qiraa = fields["qiraa"]
        mushaf.rawi = Rawi.objects.filter(name=qiraa).first() if qiraa else None

    if "ijam_mode" in fields and fields["ijam_mode"] in IjamModeChoices.values:
        # Deliberately not locked behind ``processed_page_count`` the way the riwaya
        # is: this changes nothing already written, only how the next word run reads
        # a page — and you want to set it *after* seeing how often a run reports a
        # word short, which is the whole way of telling whether it fits this script.
        mushaf.ijam_mode = fields["ijam_mode"]
    if "line_png_size" in fields and fields["line_png_size"] in LinePngSizeChoices.values:
        # Affects future exports only — pages already exported keep the size
        # they were written at until they are exported again.
        mushaf.line_png_size = fields["line_png_size"]
    if "line_png_dpi" in fields and fields["line_png_dpi"] in LinePngDpiChoices.values:
        # Future export copies only. The loose line images are always 300 DPI.
        mushaf.line_png_dpi = fields["line_png_dpi"]

    bounds_changed = False
    if "first_quran_pdf_page" in fields or "last_quran_pdf_page" in fields:
        first = fields.get("first_quran_pdf_page", mushaf.first_quran_pdf_page)
        last = fields.get("last_quran_pdf_page", mushaf.last_quran_pdf_page)
        validators.validate_pdf_bounds(first, last, mushaf.pdf_page_count)
        bounds_changed = first != mushaf.first_quran_pdf_page or last != mushaf.last_quran_pdf_page
        if bounds_changed and mushaf.pages.exists():
            raise HttpError(409, i18n.t("bounds_locked"))
        mushaf.first_quran_pdf_page = first
        mushaf.last_quran_pdf_page = last

    mushaf.save()
    if bounds_changed:
        activity.emit(
            mushaf,
            ActivityTypeChoices.BOUNDS_SET,
            {"first": mushaf.first_quran_pdf_page, "last": mushaf.last_quran_pdf_page},
            actor=user,
        )
    return get_mushaf_dict(mushaf.id, user=user)


def delete_mushaf(mushaf_id: uuid.UUID, *, user: User) -> None:
    """Delete a mushaf, all its pages/lines/segments/templates with it, and every file
    that no other mushaf uses."""
    # Imported here: the export services read their mushaf through this module.
    from api.services.exports.copies import delete_files_of_copy, list_export_copies

    mushaf = get_mushaf(mushaf_id, user=user)
    export_copies = list_export_copies(mushaf)
    files = list_files_only_of_mushaf(mushaf)
    # The rows go first: a row must never point at a deleted file, while a file without a
    # row only takes space.
    mushaf.delete()
    delete_row_of_unused_pdf(mushaf.pdf_sha256)
    get_file_storage().delete_files(files)
    for copy in export_copies:
        delete_files_of_copy(copy)


def serialize_template(template: Template) -> dict:
    """A template as the API shows it. A re-captured crop is saved over its old file,
    so the image URL carries a version (``build_versioned_media_url``)."""
    return {
        "id": template.id,
        "type": template.type,
        "image_url": build_versioned_media_url(template.image.name, template.updated_at) or "",
        "ignore_rects": template.ignore_rects,
    }


def list_templates(mushaf_id: uuid.UUID, *, user: User) -> list[dict]:
    """All saved templates for a mushaf (so the editor can rehydrate on revisit)."""
    mushaf = get_mushaf(mushaf_id, user=user, write=False)
    return [serialize_template(t) for t in mushaf.templates.order_by("type")]


def upsert_template(
    *,
    user: User,
    mushaf_id: uuid.UUID,
    template_type: str,
    image: UploadedFile | None,
    ignore_x: int | None,
    ignore_y: int | None,
    ignore_w: int | None,
    ignore_h: int | None,
) -> dict:
    """Create or replace one template (unique per mushaf+type).

    ``image`` is optional: omit it to update only the ignore region of an existing
    template (e.g. when the picture is already in the DB after a reload).
    """
    if template_type not in TemplateTypeChoices.values:
        raise HttpError(400, i18n.t("invalid_template_type", template_type=template_type))

    mushaf = get_mushaf(mushaf_id, user=user)
    ignore_rect: dict = {}
    if None not in (ignore_x, ignore_y, ignore_w, ignore_h):
        ignore_rect = {"x": ignore_x, "y": ignore_y, "w": ignore_w, "h": ignore_h}

    if image is None and not Template.objects.filter(mushaf=mushaf, type=template_type).exists():
        raise HttpError(400, i18n.t("template_image_required"))

    template, _ = Template.objects.update_or_create(
        mushaf=mushaf, type=template_type, defaults={"ignore_rects": ignore_rect}
    )
    if image is not None:
        # The storage saves over a name already taken, so a redrawn crop normally
        # replaces "<type>.png" in place. A row saved before that may still point
        # at a suffixed copy ("<type>_AbC1234.png"), which the new save leaves
        # behind. Only the row's current image is ever read, so that one can go.
        superseded = template.image.name
        template.image.save(f"{template_type}.png", image, save=True)
        if superseded and superseded != template.image.name:
            try:
                template.image.storage.delete(superseded)
            except OSError:
                logger.warning("Could not delete superseded template image %s", superseded)
    activity.emit(mushaf, ActivityTypeChoices.TEMPLATE_SAVED, {"template_type": template_type}, actor=user)
    return serialize_template(template)


def find_pdf_page(mushaf: Mushaf, page_number: int) -> int:
    """The PDF page that a page of the mushaf is on (honoring a per-page source override).
    404 outside the mushaf's range."""
    validators.validate_page_number(mushaf, page_number)
    override = (
        Page.objects.filter(mushaf=mushaf, page_number=page_number).values_list("source_pdf_page", flat=True).first()
    )
    return pdf.logical_to_pdf_index(mushaf.first_quran_pdf_page, page_number, override)
