"""The portable work bundle: export, import, and what import refuses.

The load-bearing property is the sha256 contract — a bundle's geometry is only
meaningful over the PDF it came from, so importing onto a different PDF must
fail loudly rather than produce plausible-looking nonsense.
"""

import io
import json
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from ninja.errors import HttpError

from api.models import EraseStroke, Line, Mushaf, Page, Segment, Template
from api.services import bundle
from api.services import mushaf as mushaf_service
from api.tests.helpers import (
    ApiTestCase,
    MediaTestCase,
    default_user,
    make_pdf_bytes,
    make_png_bytes,
    make_user,
)

SHARED_PDF = make_pdf_bytes(4)
OTHER_PDF = make_pdf_bytes(7)


def _create(owner, name, pdf_bytes=SHARED_PDF):
    return mushaf_service.create_mushaf(
        owner=owner,
        pdf_file=SimpleUploadedFile("m.pdf", pdf_bytes, "application/pdf"),
        name=name,
        qiraa=None,
        first_quran_pdf_page=1,
        last_quran_pdf_page=None,
    )["mushaf"]


def _with_work(owner, name, pdf_bytes=SHARED_PDF):
    """A mushaf with a small but complete tree, plus a template."""
    mushaf = Mushaf.objects.get(id=_create(owner, name, pdf_bytes)["id"])
    for page_number in (1, 2):
        page = Page.objects.create(
            mushaf=mushaf,
            page_number=page_number,
            bbox_x=11,
            bbox_y=22,
            bbox_w=505,
            bbox_h=707,
            reviewed=page_number == 1,
            lines_finalized=page_number == 1,
            line_padding=14 if page_number == 1 else None,
            sura_header_padding=-6 if page_number == 1 else None,
        )
        for line_number in (1, 2, 3):
            line = Line.objects.create(
                page=page,
                line_number=line_number,
                bbox_x=11,
                bbox_y=30 * line_number,
                bbox_w=480,
                bbox_h=42,
                erase_edge_ink=line_number == 2,
            )
            Segment.objects.create(
                line=line,
                segment_order=1,
                bbox_x=11,
                bbox_w=210,
                has_separator=True,
                aya_number=page_number * 10 + line_number,
            )
            EraseStroke.objects.create(line=line, brush_size=7, points=[[1, 2], [3, 4]])
    mushaf_service.upsert_template(
        user=owner,
        mushaf_id=mushaf.id,
        template_type="sura_header",
        image=SimpleUploadedFile("t.png", make_png_bytes((30, 30)), "image/png"),
        ignore_x=1,
        ignore_y=2,
        ignore_w=3,
        ignore_h=4,
    )
    return mushaf


def _export_bytes(mushaf, user):
    _, buffer = bundle.build_mushaf_bundle(mushaf.id, user=user)
    data = buffer.read()
    buffer.close()
    return data


def _drop_bands(data: bytes) -> bytes:
    """The same bundle as one written before lines kept a band."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            raw = source.read(name)
            if name == bundle.PAGES_NAME:
                document = json.loads(raw)
                for page in document["pages"]:
                    for line in page["lines"]:
                        line.pop("band_y")
                        line.pop("band_h")
                raw = json.dumps(document).encode()
            target.writestr(name, raw)
    return out.getvalue()


def _upload(data: bytes, name="work.zip"):
    return SimpleUploadedFile(name, data, "application/zip")


class ExportTests(MediaTestCase):
    def setUp(self):
        self.alice = default_user()

    def test_bundle_contains_the_expected_members(self):
        mushaf = _with_work(self.alice, "Exported")
        with zipfile.ZipFile(io.BytesIO(_export_bytes(mushaf, self.alice))) as archive:
            names = set(archive.namelist())
        self.assertIn("manifest.json", names)
        self.assertIn("pages.json", names)
        self.assertIn("templates/sura_header.png", names)

    def test_manifest_names_the_pdf_by_hash(self):
        mushaf = _with_work(self.alice, "Hashed")
        with zipfile.ZipFile(io.BytesIO(_export_bytes(mushaf, self.alice))) as archive:
            manifest = json.loads(archive.read("manifest.json"))

        self.assertEqual(manifest["schema"], "mushaf-work/v2")
        self.assertEqual(manifest["mushaf"]["pdf_sha256"], mushaf.pdf_sha256)
        self.assertEqual(
            manifest["counts"],
            {
                "pages": 2,
                "lines": 6,
                "segments": 6,
                "erase_strokes": 6,
            },
        )

    def test_the_pdf_itself_is_not_in_the_bundle(self):
        """A bundle must stay small enough to email; the hash stands in for the PDF."""
        mushaf = _with_work(self.alice, "NoPdf")
        data = _export_bytes(mushaf, self.alice)
        self.assertNotIn(b"%PDF", data)
        self.assertLess(len(data), 200_000)


class RoundTripTests(MediaTestCase):
    def setUp(self):
        self.alice = default_user()

    def test_work_survives_an_export_import_round_trip(self):
        source = _with_work(self.alice, "Source")
        data = _export_bytes(source, self.alice)
        # A second mushaf built from the *same* PDF — the supported case.
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        result = bundle.apply_bundle(target.id, _upload(data), user=self.alice)

        self.assertEqual(result["pages_imported"], 2)
        self.assertEqual(result["lines_imported"], 6)
        self.assertEqual(target.pages.count(), source.pages.count())
        self.assertEqual(
            Line.objects.filter(page__mushaf=target).count(),
            Line.objects.filter(page__mushaf=source).count(),
        )
        self.assertEqual(
            Segment.objects.filter(line__page__mushaf=target).count(),
            Segment.objects.filter(line__page__mushaf=source).count(),
        )
        self.assertEqual(
            EraseStroke.objects.filter(line__page__mushaf=target).count(),
            EraseStroke.objects.filter(line__page__mushaf=source).count(),
        )

    def test_geometry_and_aya_numbers_match_exactly(self):
        source = _with_work(self.alice, "Source")
        data = _export_bytes(source, self.alice)
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        bundle.apply_bundle(target.id, _upload(data), user=self.alice)

        page = target.pages.get(page_number=2)
        self.assertEqual((page.bbox_x, page.bbox_y, page.bbox_w, page.bbox_h), (11, 22, 505, 707))
        self.assertFalse(page.reviewed)
        self.assertTrue(target.pages.get(page_number=1).reviewed)
        self.assertFalse(page.lines_finalized)
        self.assertTrue(target.pages.get(page_number=1).lines_finalized)
        first = target.pages.get(page_number=1)
        self.assertEqual((first.line_padding, first.sura_header_padding), (14, -6))
        self.assertEqual((page.line_padding, page.sura_header_padding), (None, None))

        for line_number in (1, 2, 3):
            line = Line.objects.get(page=page, line_number=line_number)
            self.assertEqual(line.bbox_y, 30 * line_number)
            self.assertEqual(
                list(line.segments.values_list("aya_number", flat=True)),
                [20 + line_number],
                f"line {line_number} kept the wrong segment",
            )
            self.assertEqual(line.erase_strokes.count(), 1)
            self.assertEqual(line.erase_edge_ink, line_number == 2)

    def test_the_band_survives_the_round_trip(self):
        source = _with_work(self.alice, "Source")
        for line in Line.objects.filter(page__mushaf=source):
            Line.objects.filter(pk=line.pk).update(band_y=line.bbox_y + 5, band_h=32)
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        bundle.apply_bundle(target.id, _upload(_export_bytes(source, self.alice)), user=self.alice)

        bands = list(
            Line.objects.filter(page__mushaf=target)
            .order_by("page__page_number", "line_number")
            .values_list("bbox_y", "band_y", "band_h")
        )
        self.assertEqual(bands, [(30 * n, 30 * n + 5, 32) for _ in (1, 2) for n in (1, 2, 3)])

    def test_a_bundle_from_before_bands_takes_the_finalize_padding_off(self):
        """Page 1 was padded by 14 in Finalize; page 2 never was."""
        source = _with_work(self.alice, "Source")
        data = _drop_bands(_export_bytes(source, self.alice))
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        bundle.apply_bundle(target.id, _upload(data), user=self.alice)

        for page_number, expected in ((1, lambda n: (30 * n + 14, 14)), (2, lambda n: (30 * n, 42))):
            for line in Line.objects.filter(page__mushaf=target, page__page_number=page_number):
                self.assertEqual((line.band_y, line.band_h), expected(line.line_number))

    def test_templates_survive_the_round_trip(self):
        source = _with_work(self.alice, "Source")
        data = _export_bytes(source, self.alice)
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        bundle.apply_bundle(target.id, _upload(data), user=self.alice)

        template = Template.objects.get(mushaf=target, type="sura_header")
        self.assertEqual(template.ignore_rects, {"x": 1, "y": 2, "w": 3, "h": 4})
        self.assertTrue(template.image)

    def test_import_leaves_the_source_untouched(self):
        source = _with_work(self.alice, "Source")
        data = _export_bytes(source, self.alice)
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        bundle.apply_bundle(target.id, _upload(data), user=self.alice)
        target.pages.all().delete()

        self.assertEqual(source.pages.count(), 2)


class ImportRefusalTests(MediaTestCase):
    def setUp(self):
        self.alice = default_user()
        self.source = _with_work(self.alice, "Source")
        self.data = _export_bytes(self.source, self.alice)

    def test_a_different_pdf_is_refused_with_both_hashes(self):
        """The whole point of the format's sha256 contract."""
        other = Mushaf.objects.get(id=_create(self.alice, "DifferentPdf", OTHER_PDF)["id"])

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(other.id, _upload(self.data), user=self.alice)

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn(self.source.pdf_sha256[:12], str(ctx.exception))
        self.assertIn(other.pdf_sha256[:12], str(ctx.exception))
        self.assertEqual(other.pages.count(), 0)

    def test_existing_pages_block_import_unless_replacing(self):
        target = _with_work(self.alice, "AlreadyWorked")

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(target.id, _upload(self.data), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 409)

        result = bundle.apply_bundle(target.id, _upload(self.data), user=self.alice, replace=True)
        self.assertEqual(result["pages_imported"], 2)
        self.assertEqual(target.pages.count(), 2)

    def test_an_unknown_schema_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"schema": "mushaf-work/v99"}))
            archive.writestr("pages.json", json.dumps({"pages": []}))
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(target.id, _upload(buffer.getvalue()), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_a_non_zip_is_refused(self):
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])
        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(target.id, _upload(b"definitely not a zip"), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_a_zip_missing_pages_json_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"schema": bundle.SCHEMA}))
        target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(target.id, _upload(buffer.getvalue()), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_you_cannot_import_into_someone_elses_mushaf(self):
        bob = make_user("bob@example.com")
        target = Mushaf.objects.get(id=_create(self.alice, "Mine")["id"])

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(target.id, _upload(self.data), user=bob)
        self.assertEqual(ctx.exception.status_code, 404)


class HostileArchiveTests(MediaTestCase):
    """Bundles are user uploads, so the reader must not trust the archive."""

    def setUp(self):
        self.alice = default_user()
        self.target = Mushaf.objects.get(id=_create(self.alice, "Target")["id"])

    def test_a_traversal_member_is_simply_never_read(self):
        """Members are fetched by exact name, so ../ entries match nothing."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "schema": bundle.SCHEMA,
                        "mushaf": {"pdf_sha256": self.target.pdf_sha256},
                        "templates": [{"type": "sura_header", "ignore_rects": {}}],
                    }
                ),
            )
            archive.writestr("pages.json", json.dumps({"pages": []}))
            archive.writestr("../../../../evil.png", b"pwned")
            archive.writestr("templates/../../evil2.png", b"pwned")

        result = bundle.apply_bundle(self.target.id, _upload(buffer.getvalue()), user=self.alice)

        # Import succeeds and the hostile members are ignored, not extracted.
        self.assertEqual(result["pages_imported"], 0)
        template = Template.objects.get(mushaf=self.target, type="sura_header")
        self.assertFalse(template.image)

    def test_an_oversized_member_is_refused_before_decompression(self):
        """A zip bomb: tiny compressed, enormous declared size."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", b"{" + b" " * (bundle.MAX_JSON_BYTES + 1))
            archive.writestr("pages.json", json.dumps({"pages": []}))

        with self.assertRaises(HttpError) as ctx:
            bundle.apply_bundle(self.target.id, _upload(buffer.getvalue()), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)


class BundleApiTests(ApiTestCase):
    def test_download_then_import_over_http(self):
        source = _with_work(self.user, "ApiSource")
        target = Mushaf.objects.get(id=_create(self.user, "ApiTarget")["id"])

        download = self.client.get(f"/api/mushafs/{source.id}/bundle")
        self.assertEqual(download.status_code, 200)
        data = b"".join(download.streaming_content)

        resp = self.client.post(
            f"/api/mushafs/{target.id}/import",
            data={"file": _upload(data)},
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["pages_imported"], 2)
        self.assertEqual(target.pages.count(), 2)

    def test_replace_query_param_is_wired_up(self):
        """The UI sends ?replace=true; make sure Ninja actually parses it."""
        source = _with_work(self.user, "ApiSource")
        target = _with_work(self.user, "ApiTargetWithWork")
        data = _export_bytes(source, self.user)

        blocked = self.client.post(f"/api/mushafs/{target.id}/import", data={"file": _upload(data)})
        self.assertEqual(blocked.status_code, 409)

        allowed = self.client.post(
            f"/api/mushafs/{target.id}/import?replace=true",
            data={"file": _upload(data)},
        )
        self.assertEqual(allowed.status_code, 200, allowed.content)
        self.assertEqual(allowed.json()["pages_imported"], 2)

    def test_mismatched_pdf_is_a_409_over_http(self):
        source = _with_work(self.user, "ApiSource")
        other = Mushaf.objects.get(id=_create(self.user, "ApiOther", OTHER_PDF)["id"])
        data = _export_bytes(source, self.user)

        resp = self.client.post(
            f"/api/mushafs/{other.id}/import",
            data={"file": _upload(data)},
        )

        self.assertEqual(resp.status_code, 409)


class InspectTests(MediaTestCase):
    """Finding a bundle's home by checksum, so the user need not know the sha.

    Detection is a convenience, never an authority: whatever it returns, the
    import still re-checks the hash against the mushaf the user picks.
    """

    def setUp(self):
        self.alice = default_user()
        self.source = _with_work(self.alice, "Source")
        self.data = _export_bytes(self.source, self.alice)

    def test_it_finds_the_mushaf_the_bundle_came_from(self):
        result = bundle.inspect_bundle(_upload(self.data), user=self.alice)

        self.assertEqual(result["bundle"]["pdf_sha256"], self.source.pdf_sha256)
        self.assertEqual(result["bundle"]["name"], "Source")
        self.assertEqual(result["bundle"]["pages"], 2)
        self.assertEqual([m["id"] for m in result["matches"]], [self.source.id])

    def test_a_mushaf_from_a_different_pdf_is_not_offered(self):
        _create(self.alice, "DifferentPdf", OTHER_PDF)

        result = bundle.inspect_bundle(_upload(self.data), user=self.alice)

        self.assertEqual([m["name"] for m in result["matches"]], ["Source"])

    def test_every_mushaf_built_from_that_pdf_is_offered(self):
        """The same PDF may be registered more than once, on purpose."""
        twin = _create(self.alice, "SamePdfAgain")

        result = bundle.inspect_bundle(_upload(self.data), user=self.alice)

        self.assertEqual(
            {m["id"] for m in result["matches"]},
            {self.source.id, twin["id"]},
        )

    def test_matches_carry_what_an_import_would_overwrite(self):
        """So the dialog can warn *before* the request, not after a 409."""
        result = bundle.inspect_bundle(_upload(self.data), user=self.alice)

        (match,) = result["matches"]
        self.assertEqual(match["processed_page_count"], 2)

    def test_divergent_bounds_are_flagged_before_the_import(self):
        twin = Mushaf.objects.get(id=_create(self.alice, "OtherBounds")["id"])
        twin.first_quran_pdf_page = 2
        twin.save(update_fields=["first_quran_pdf_page"])

        result = bundle.inspect_bundle(_upload(self.data), user=self.alice)
        flags = {m["name"]: m["bounds_differ"] for m in result["matches"]}

        self.assertTrue(flags["OtherBounds"])
        self.assertFalse(flags["Source"])

    def test_someone_elses_mushaf_is_never_offered(self):
        """Detection must not become an oracle for who else holds a PDF."""
        bob = make_user("bob@example.com")
        bobs = _create(bob, "BobsCopy")

        result = bundle.inspect_bundle(_upload(self.data), user=bob)

        # Bob's own mushaf from the same PDF is his to see; Alice's is not.
        self.assertEqual([m["id"] for m in result["matches"]], [bobs["id"]])

    def test_no_match_is_an_empty_list_not_an_error(self):
        """Nothing fitting is an answer the dialog renders, not a failure."""
        bob = make_user("nomushafs@example.com")

        result = bundle.inspect_bundle(_upload(self.data), user=bob)

        self.assertEqual(result["matches"], [])
        self.assertEqual(result["bundle"]["pdf_original_name"], "m.pdf")

    def test_inspecting_writes_nothing(self):
        target = Mushaf.objects.get(id=_create(self.alice, "Untouched")["id"])

        bundle.inspect_bundle(_upload(self.data), user=self.alice)

        self.assertEqual(target.pages.count(), 0)
        self.assertEqual(self.source.pages.count(), 2)

    def test_a_non_zip_is_refused(self):
        with self.assertRaises(HttpError) as ctx:
            bundle.inspect_bundle(_upload(b"not a zip at all"), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_an_unknown_schema_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"schema": "mushaf-work/v99"}))
            archive.writestr("pages.json", json.dumps({"pages": []}))

        with self.assertRaises(HttpError) as ctx:
            bundle.inspect_bundle(_upload(buffer.getvalue()), user=self.alice)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_a_hostile_manifest_does_not_crash_the_reader(self):
        """Every value in an upload is attacker-controlled, including the types."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "manifest.json",
                json.dumps({"schema": bundle.SCHEMA, "mushaf": "not-an-object"}),
            )
            archive.writestr("pages.json", json.dumps({"pages": []}))

        result = bundle.inspect_bundle(_upload(buffer.getvalue()), user=self.alice)

        self.assertEqual(result["matches"], [])
        self.assertEqual(result["bundle"]["pdf_sha256"], "")


class InspectApiTests(ApiTestCase):
    def test_inspect_over_http_names_the_mushaf_to_import_into(self):
        source = _with_work(self.user, "ApiSource")
        data = _export_bytes(source, self.user)

        resp = self.client.post("/api/bundles/inspect", data={"file": _upload(data)})

        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertEqual(body["bundle"]["pdf_sha256"], source.pdf_sha256)
        self.assertEqual([m["id"] for m in body["matches"]], [str(source.id)])
        self.assertIn("processed_page_count", body["matches"][0])
        self.assertIn("bounds_differ", body["matches"][0])

    def test_inspect_requires_a_session(self):
        source = _with_work(self.user, "ApiSource")
        data = _export_bytes(source, self.user)
        self.client.logout()

        resp = self.client.post("/api/bundles/inspect", data={"file": _upload(data)})

        self.assertEqual(resp.status_code, 401)

    def test_the_detected_id_is_accepted_by_the_import_endpoint(self):
        """The whole flow: inspect names a mushaf, import applies it there."""
        source = _with_work(self.user, "ApiSource")
        _create(self.user, "ApiTarget")
        data = _export_bytes(source, self.user)

        detected = self.client.post("/api/bundles/inspect", data={"file": _upload(data)}).json()
        target_id = next(m["id"] for m in detected["matches"] if m["name"] == "ApiTarget")
        applied = self.client.post(f"/api/mushafs/{target_id}/import", data={"file": _upload(data)})

        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertEqual(applied.json()["pages_imported"], 2)
