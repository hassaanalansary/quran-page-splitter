"""Calibration history survives regeneration and copying."""

import io
import json
import uuid
import zipfile
from copy import deepcopy
from functools import partial

import numpy as np
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from ninja.errors import HttpError

from api.models import (
    CalibrationReview,
    CalibrationRevision,
    CalibrationSnapshot,
    FingerprintGroup,
    FingerprintLibrary,
    FingerprintShape,
    Line,
    LineWord,
    Page,
    RemovedShape,
)
from api.services import bundle, cloning
from api.services import mushaf as mushaf_service
from api.services.calibration_examples import LIBRARY_VERSION
from api.tests.helpers import MediaTestCase, bare_mushaf, make_png_bytes
from core.word_boundary.examples import FEATURE_COUNT, FEATURE_VERSION


class CalibrationPersistenceTests(MediaTestCase):
    def setUp(self):
        self.mushaf = bare_mushaf("Calibration")
        self.page = Page.objects.create(mushaf=self.mushaf, page_number=7)
        self.line = Line.objects.create(page=self.page, line_number=2, bbox_x=0, bbox_y=0, bbox_w=500, bbox_h=50)
        self.word = LineWord.objects.create(line=self.line, position=0, start_x=200, end_x=150)

    def _snapshot(self):
        snapshot = CalibrationSnapshot(
            mushaf=self.mushaf,
            page_number=7,
            line_number=2,
            source_line_id=self.line.pk,
            fingerprint="a" * 64,
            metadata={"crop": [0, 0, 500, 50]},
        )
        snapshot.image.save("image.png", ContentFile(make_png_bytes()), save=False)
        snapshot.labels.save("labels.png", ContentFile(make_png_bytes()), save=False)
        snapshot.save()
        return snapshot

    def _calibration(self):
        snapshot = self._snapshot()
        payload = {
            "format": 2,
            "lines": [{"snapshot_id": str(snapshot.pk)}],
            "baseline_lines": [{"snapshot_id": str(snapshot.pk)}],
            "context": {"reference": {"snapshot_id": str(snapshot.pk)}},
        }
        review = CalibrationReview.objects.create(
            mushaf=self.mushaf, page_number=7, revision=2, confirmed_revision=1, payload=payload
        )
        CalibrationRevision.objects.create(review=review, number=1, kind="confirmed", payload=payload)
        CalibrationRevision.objects.create(
            review=review, number=2, kind="processed", payload={"draft": payload}, request_id=uuid.uuid4()
        )
        confirmed = review.revisions.get(number=1)
        library_row = FingerprintLibrary.objects.create(
            mushaf=self.mushaf,
            version=4,
            comparison="descriptor32",
            limit=0.27,
            feature_version=FEATURE_VERSION,
            library_version=LIBRARY_VERSION,
        )
        group = FingerprintGroup.objects.create(library=library_row, role="mark", key=":fatha")
        FingerprintShape.objects.create(
            library=library_row,
            group=group,
            snapshot=snapshot,
            blob_id=3,
            revision=confirmed,
            is_fingerprint=True,
            looks_right=True,
            features=np.arange(FEATURE_COUNT, dtype=np.float64).tobytes(),
        )
        RemovedShape.objects.create(mushaf=self.mushaf, snapshot=snapshot, blob_id=5, role="mark", key=":kasra")
        return snapshot, review

    def test_bulk_line_deletion_keeps_snapshots(self):
        snapshot = self._snapshot()
        line_id = self.line.pk
        self.page.lines.all().delete()
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.source_line_id, line_id)
        # Words go with their lines; nothing is archived, since none were cut by hand.
        self.assertFalse(LineWord.objects.exists())
        self.assertFalse(CalibrationReview.objects.exists())

    def test_page_deletion_keeps_numeric_review_identity(self):
        _, review = self._calibration()
        self.page.delete()
        kept = CalibrationReview.objects.get(mushaf=self.mushaf, page_number=7)
        self.assertEqual((kept.pk, kept.revision, kept.confirmed_revision), (review.pk, 2, 1))
        self.assertEqual(kept.revisions.count(), 2)

    def test_mushaf_deletion_does_not_resurrect_reviews(self):
        self._calibration()
        self.mushaf.delete()
        self.assertFalse(CalibrationReview.objects.exists())
        self.assertFalse(CalibrationSnapshot.objects.exists())

    def test_revision_is_immutable_and_requests_are_unique(self):
        _, review = self._calibration()
        revision = review.revisions.get(number=2)
        revision.payload = {"replacement": True}
        with self.assertRaises(ValidationError):
            revision.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            CalibrationRevision.objects.create(
                review=review, number=3, kind="processed", request_id=revision.request_id
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            CalibrationRevision.objects.create(review=review, number=1, kind="processed")

    def _assert_copied(self, target, source_snapshot, *, with_shapes=True):
        snapshot = target.calibration_snapshots.get()
        self.assertNotEqual(snapshot.pk, source_snapshot.pk)
        # The copy's own line, with the original's id kept as provenance.
        copied_line = target.pages.get(page_number=7).lines.get(line_number=2)
        self.assertEqual(snapshot.source_line_id, copied_line.pk)
        self.assertEqual(snapshot.metadata["source_line_id"], str(self.line.pk))
        self.assertEqual(snapshot.metadata["source_mushaf_id"], str(self.mushaf.pk))
        for name in ("image", "labels"):
            stored = getattr(snapshot, name)
            source = getattr(source_snapshot, name)
            with stored.open("rb") as copied, source.open("rb") as original:
                self.assertEqual(copied.read(), original.read())
        review = target.calibration_reviews.get()
        self.assertEqual((review.revision, review.confirmed_revision), (2, 1))
        self.assertEqual(review.payload["baseline_lines"][0]["snapshot_id"], str(snapshot.pk))
        self.assertEqual(review.payload["context"]["reference"]["snapshot_id"], str(snapshot.pk))
        self.assertEqual(review.revisions.get(number=1).payload["lines"][0]["snapshot_id"], str(snapshot.pk))
        self.assertEqual(review.revisions.get(number=1).kind, "confirmed")
        # The fingerprint set itself, its ids the target's own.
        library_row = FingerprintLibrary.objects.get(mushaf=target)
        self.assertEqual(
            (library_row.comparison, library_row.limit, library_row.needs_rebuild), ("descriptor32", 0.27, False)
        )
        self.assertGreaterEqual(library_row.version, 1)
        removed = target.removed_shapes.get()
        self.assertEqual((removed.snapshot_id, removed.blob_id, removed.key), (snapshot.pk, 5, ":kasra"))
        if with_shapes:
            shape = library_row.shapes.get()
            self.assertEqual((shape.snapshot_id, shape.blob_id, shape.looks_right), (snapshot.pk, 3, True))
            self.assertEqual(shape.revision_id, review.revisions.get(number=1).pk)
            np.testing.assert_array_equal(
                np.frombuffer(bytes(shape.features), dtype=np.float64), np.arange(FEATURE_COUNT, dtype=np.float64)
            )
        self.assertEqual(copied_line.words.get().end_x, 150)

    def test_clone_copies_history_files_and_the_fingerprint_set(self):
        source_snapshot, _ = self._calibration()
        target = cloning.duplicate(self.mushaf, owner=self.mushaf.owner)
        self._assert_copied(target, source_snapshot)
        copied = target.calibration_snapshots.get()
        self.assertEqual(
            (copied.image.name, copied.labels.name), (source_snapshot.image.name, source_snapshot.labels.name)
        )
        # The files are the source's, and stay when the source goes.
        mushaf_service.delete_mushaf(self.mushaf.pk, user=self.mushaf.owner)
        for stored in (copied.image, copied.labels):
            self.assertTrue(stored.storage.exists(stored.name))
        mushaf_service.delete_mushaf(target.pk, user=target.owner)
        for stored in (copied.image, copied.labels):
            self.assertFalse(stored.storage.exists(stored.name))

    def test_bundle_v2_round_trip_and_v1_compatibility(self):
        source_snapshot, _ = self._calibration()
        _, output = bundle.build_mushaf_bundle(self.mushaf.pk, user=self.mushaf.owner)
        with output:
            data = output.read()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(json.loads(archive.read("manifest.json"))["schema"], "mushaf-work/v2")
            self.assertIn("calibration.json", archive.namelist())
            members = {name: archive.read(name) for name in archive.namelist()}
        target = bare_mushaf("Imported", owner=self.mushaf.owner)
        bundle.apply_bundle(target.pk, SimpleUploadedFile("work.zip", data), user=target.owner)
        # A bundle carries no features, and this line's stand-in image measures none.
        self._assert_copied(target, source_snapshot, with_shapes=False)
        imported = target.calibration_snapshots.get()
        for stored in (imported.image, imported.labels):
            self.assertTrue(stored.name.startswith(f"mushafs/{target.pk}/calibration/"))

        manifest = json.loads(members["manifest.json"])
        manifest["schema"] = "mushaf-work/v1"
        legacy = io.BytesIO()
        with zipfile.ZipFile(legacy, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("pages.json", members["pages.json"])
        old_target = bare_mushaf("Legacy import", owner=self.mushaf.owner)
        bundle.apply_bundle(old_target.pk, SimpleUploadedFile("v1.zip", legacy.getvalue()), user=old_target.owner)
        self.assertEqual(old_target.pages.count(), 1)
        self.assertFalse(old_target.calibration_reviews.exists())

    def test_import_appends_history_without_mutating_target_revisions(self):
        self._calibration()
        target = bare_mushaf("Existing target", owner=self.mushaf.owner)
        review = CalibrationReview.objects.create(mushaf=target, page_number=7, revision=1)
        original = CalibrationRevision.objects.create(
            review=review, number=1, kind="legacy", payload={"original": True}
        )
        _, output = bundle.build_mushaf_bundle(self.mushaf.pk, user=self.mushaf.owner)
        with output:
            bundle.apply_bundle(target.pk, SimpleUploadedFile("work.zip", output.read()), user=target.owner)
        review.refresh_from_db()
        original.refresh_from_db()
        self.assertEqual((review.revision, review.confirmed_revision), (3, 2))
        self.assertEqual(original.payload, {"original": True})

    def test_missing_snapshot_file_rejects_bundle_and_rolls_back_rows(self):
        self._calibration()
        _, output = bundle.build_mushaf_bundle(self.mushaf.pk, user=self.mushaf.owner)
        corrupt = io.BytesIO()
        with output, zipfile.ZipFile(output) as source, zipfile.ZipFile(corrupt, "w") as archive:
            for name in source.namelist():
                if not name.endswith("/labels.png"):
                    archive.writestr(name, source.read(name))
        target = bare_mushaf("Corrupt", owner=self.mushaf.owner)
        with self.assertRaises(HttpError):
            bundle.apply_bundle(target.pk, SimpleUploadedFile("bad.zip", corrupt.getvalue()), user=target.owner)
        self.assertFalse(target.calibration_snapshots.exists())
        self.assertFalse(target.pages.exists())

    def test_recursive_reference_remapping_does_not_mutate_source_payload(self):
        snapshot, _ = self._calibration()
        payload = bundle.serialize_calibration(self.mushaf)
        before = deepcopy(payload)
        target = bare_mushaf("Direct copy", owner=self.mushaf.owner)
        bundle.restore_calibration(target, payload, partial(cloning.share_snapshot_files, self.mushaf))
        self.assertEqual(payload, before)
        self.assertNotEqual(target.calibration_reviews.get().payload["lines"][0]["snapshot_id"], str(snapshot.pk))
