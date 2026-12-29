"""The files that go with a mushaf when it is deleted.

Everything a mushaf made is in its own folder, ``mushafs/<id>/``. Two kinds of file are
shared, so they stay as long as another mushaf uses them:

* the PDF, in ``pdfs/``, and the images of its pages, in ``pages/``: every mushaf made from
  the same PDF;
* the word snapshots: a duplicate uses those of the mushaf it was copied from. They never
  change, so there is no reason for a second copy of 18,000 files (``services.cloning``).

The export copies are not listed here: they have a storage of their own
(``services.exports.copies``).
"""

from __future__ import annotations

from pathlib import PurePosixPath

from django.db.models import Q

from api.models import CalibrationSnapshot, Mushaf, mushaf_dir
from api.services.calibration_feature_files import name_features_file
from api.services.files.stored_files import get_file_storage
from api.services.page_images.kept_images import name_folder_of_images
from api.services.page_images.source_pdfs import is_pdf_used_by_other_mushafs


def list_files_only_of_mushaf(mushaf: Mushaf) -> list[str]:
    """Every stored file that no other mushaf uses. Asked before the mushaf's rows go, as
    they say which files it uses."""
    folder = mushaf_dir(mushaf.id)
    names = {stored.name for stored in get_file_storage().list_files(folder)}
    names |= list_snapshot_files_of_mushaf(mushaf)
    folders_in_use = list_snapshot_folders_used_by_others(mushaf)
    names = {name for name in names if str(PurePosixPath(name).parent) not in folders_in_use}
    for field_name in ("pdf_file", "thumbnail"):
        name = getattr(mushaf, field_name).name
        if name and not is_file_used_by_other_mushafs(mushaf, field_name, name):
            names.add(name)
    if not is_pdf_used_by_other_mushafs(mushaf):
        page_images = get_file_storage().list_files(name_folder_of_images(mushaf.pdf_sha256))
        names.update(stored.name for stored in page_images)
    return sorted(names)


def list_snapshot_files_of_mushaf(mushaf: Mushaf) -> set[str]:
    names: set[str | None] = set()
    for snapshot in mushaf.calibration_snapshots.only("image", "labels"):
        names.update((snapshot.image.name, snapshot.labels.name, name_features_file(snapshot)))
    return {name for name in names if name}


def list_snapshot_folders_used_by_others(mushaf: Mushaf) -> set[str]:
    """The folders of the snapshots that a duplicate of this mushaf uses, or that this
    mushaf, a duplicate itself, shares."""
    names_of_mushaf = CalibrationSnapshot.objects.filter(mushaf=mushaf).values("labels")
    names = (
        CalibrationSnapshot.objects.exclude(mushaf=mushaf)
        .filter(Q(labels__startswith=f"{mushaf_dir(mushaf.id)}/") | Q(labels__in=names_of_mushaf))
        .values_list("labels", flat=True)
    )
    return {str(PurePosixPath(name).parent) for name in names}


def is_file_used_by_other_mushafs(mushaf: Mushaf, field_name: str, name: str) -> bool:
    """Whether another mushaf's row names the same PDF, or cover. Covers have not been
    shared since each mushaf got a folder of its own, but older rows may still be."""
    return Mushaf.objects.filter(**{field_name: name}).exclude(id=mushaf.id).exists()
