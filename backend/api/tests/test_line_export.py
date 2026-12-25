"""The export job: a mushaf's stored copies, who may make one, and how they are served."""

import io
import json
import time
import uuid
import zipfile
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.files.storage import storages
from django.core.management import call_command
from django.test import Client, SimpleTestCase, override_settings
from PIL import Image

from accounts.models import User
from api.models import (
    ActivityEvent,
    ActivityTypeChoices,
    Line,
    Mushaf,
    MushafExport,
    Page,
    ProcessJob,
    ProcessJobKindChoices,
    VisibilityChoices,
)
from api.services import coordinates
from api.services import mushaf as mushaf_service
from api.services.exports.copies import list_export_copies
from api.services.exports.source_version import compute_source_version
from api.services.jobs.admission import refuse_if_mushaf_has_active_job, refuse_if_user_has_too_many_jobs
from api.services.jobs.cancellation import cancel_exports_of_mushaf
from api.services.jobs.execution import execute_job
from api.services.jobs.keep_alive import keep_job_alive
from api.services.jobs.kinds import line_export
from api.services.jobs.kinds.detection import start_detection_job
from api.services.jobs.progress import record_job_outcome
from api.tests.helpers import create_job_row, default_user, make_user
from api.tests.test_export import ExportLinesTestCase

#: Leaves every job queued, as if all the workers were busy.
LEAVE_QUEUED = "api.services.jobs.kinds.line_export.dispatch_job"


@override_settings(PROCESS_JOBS_INLINE=True, MAX_VISITOR_EXPORTS=3)
class LineExportTestCase(ExportLinesTestCase):
    """Two processed pages of one line each, the first of them reviewed. Published."""

    def setUp(self):
        super().setUp()
        self.client.force_login(default_user())
        self.visitor = Client()
        self.second_page = coordinates.write_coords_to_page(
            mushaf=self.mushaf,
            page_number=2,
            run=self.page.last_run,
            coord_page={
                "crop_box": {"x": 0, "y": 0, "w": 400, "h": 400},
                "lines": [
                    {"line_number": 1, "type": "text", "line_bbox": {"x": 100, "y": 200, "w": 200, "h": 60}},
                ],
            },
        )
        Page.objects.filter(pk=self.page.pk).update(reviewed=True)
        Mushaf.objects.filter(pk=self.mushaf.pk).update(visibility=VisibilityChoices.PUBLISHED, line_png_dpi=300)
        self.mushaf.refresh_from_db()

    def url(self, rest: str = "", base: str = "mushafs") -> str:
        return f"/api/{base}/{self.mushaf.id}/{rest}"

    def export(self, *, reviewed_only: bool = False, expect: int = 202) -> dict:
        response = self.client.post(
            self.url("exports"), {"reviewed_only": reviewed_only}, content_type="application/json"
        )
        self.assertEqual(response.status_code, expect, response.content)
        return response.json()

    def export_as_visitor(self, *, dpi: int = 200, size: str = "tight", expect: int = 202, client=None) -> dict:
        response = (client or self.visitor).post(
            self.url("exports", "gallery"),
            {"line_png_size": size, "line_png_dpi": dpi},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, expect, response.content)
        return response.json()

    def list_exports(self, base: str = "mushafs") -> dict:
        response = (self.client if base == "mushafs" else self.visitor).get(self.url("exports", base))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def choose(self, **settings) -> None:
        Mushaf.objects.filter(pk=self.mushaf.pk).update(**settings)

    def list_stored_files(self) -> list[str]:
        """Every file in the mushaf's exports folder."""
        storage = storages["exports"]
        root = f"mushafs/{self.mushaf.id}/exports"
        if not storage.exists(root):
            return []
        return [
            f"{root}/{folder}/{name}"
            for folder in storage.listdir(root)[0]
            for name in storage.listdir(f"{root}/{folder}")[1]
        ]


class ExportCopyTests(LineExportTestCase):
    def test_an_export_stores_both_zips_with_the_same_images(self):
        job = self.export()
        self.assertEqual((job["state"], job["pages_saved"], job["total"]), ("completed", 2, 2))
        copy = MushafExport.objects.get()
        self.assertEqual((copy.line_png_size, copy.line_png_dpi, copy.page_count), ("box", 300, 2))
        self.assertEqual(copy.requested_by, default_user())
        with copy.lines_zip.open("rb") as handle, zipfile.ZipFile(handle) as lines_zip:
            self.assertEqual(lines_zip.namelist(), ["page-0001/line-01.png", "page-0002/line-01.png"])
            images = [lines_zip.read(name) for name in lines_zip.namelist()]
        with copy.data_zip.open("rb") as handle, zipfile.ZipFile(handle) as data_zip:
            self.assertIsNone(data_zip.testzip())
            self.assertEqual(images, [data_zip.read(f"lines/page-000{n}/line-01.png") for n in (1, 2)])
            manifest = json.loads(data_zip.read("manifest.json"))
            line = json.loads(data_zip.read("pages/page-0002.json"))["lines"][0]
        self.assertEqual([entry["page"] for entry in manifest["pages"]], [1, 2])
        self.assertEqual((manifest["mushaf"]["png_dpi"], manifest["mushaf"]["png_size"]), (300, "box"))
        self.assertEqual((line["png"]["outdated"], line["png"]["size"]), (False, [400, 60]))
        self.assertEqual((copy.lines_zip_bytes, copy.data_zip_bytes), (copy.lines_zip.size, copy.data_zip.size))

    def test_the_file_is_stored_under_the_name_a_browser_should_save_it_as(self):
        self.choose(name="مصحف المدينة", line_png_dpi=200)
        job = self.export()
        copy = MushafExport.objects.get()
        folder = f"mushafs/{self.mushaf.id}/exports/{job['id']}"
        self.assertEqual(copy.lines_zip.name, f"{folder}/مصحف-المدينة-box-200dpi-lines.zip")
        self.assertEqual(copy.data_zip.name, f"{folder}/مصحف-المدينة-box-200dpi-export.zip")

    def test_the_owners_export_also_renews_the_images_the_viewer_shows_at_300_dpi(self):
        self.choose(line_png_dpi=150)
        self.export()
        with MushafExport.objects.get().lines_zip.open("rb") as handle, zipfile.ZipFile(handle) as lines_zip:
            copied = [Image.open(io.BytesIO(lines_zip.read(name))).size for name in lines_zip.namelist()]
        self.assertEqual(copied, [(200, 25), (200, 30)])
        shown = []
        for line in Line.objects.filter(page__mushaf=self.mushaf).order_by("page__page_number"):
            with line.line_png.open("rb") as handle:
                shown.append(Image.open(handle).size)
        self.assertEqual(shown, [(400, 50), (400, 60)])
        # What the viewer reads with them describes the 300 DPI images, not the copy.
        page = self.visitor.get(self.url("pages/1", "gallery")).json()["page"]
        png = page["lines"][0]["png"]
        self.assertEqual((page["png_dpi"], png["size"], png["outdated"]), (300, [400, 50], False))
        event = ActivityEvent.objects.get(mushaf=self.mushaf, type=ActivityTypeChoices.LINES_EXPORTED)
        self.assertEqual(event.payload, {"pages": 2, "line_png_size": "box", "line_png_dpi": 150})

    def test_only_the_reviewed_pages_when_asked(self):
        self.export(reviewed_only=True)
        self.assertEqual(MushafExport.objects.get().page_count, 1)
        self.assertEqual(self.second_page.lines.get().line_png.name or "", "")

    def test_nothing_to_export_is_refused(self):
        Page.objects.filter(mushaf=self.mushaf).update(reviewed=False)
        self.export(reviewed_only=True, expect=422)
        self.assertFalse(ProcessJob.objects.exists())

    def test_the_same_settings_replace_their_copy_and_others_add_one(self):
        self.export(reviewed_only=True)
        first_files = self.list_stored_files()
        self.export()
        copy = MushafExport.objects.get()
        self.assertEqual(copy.page_count, 2)
        self.assertEqual(sorted(self.list_stored_files()), sorted([copy.lines_zip.name, copy.data_zip.name]))
        self.assertFalse(set(first_files) & set(self.list_stored_files()))

        self.choose(line_png_dpi=200)
        self.export()
        self.assertEqual([copy["line_png_dpi"] for copy in self.list_exports()["copies"]], [200, 300])
        self.assertEqual(len(self.list_stored_files()), 4)

    def test_a_page_that_cannot_be_exported_fails_the_export_and_stores_nothing(self):
        cut = line_export.cut_page_lines

        def fail_on_page_two(mushaf, page, size):
            if page.page_number == 2:
                raise ValueError("broken page")
            return cut(mushaf, page, size)

        with mock.patch("api.services.jobs.kinds.line_export.cut_page_lines", side_effect=fail_on_page_two):
            job = self.export()
        self.assertEqual((job["state"], job["stopped_on_page"]), ("error", 2))
        self.assertEqual(self.list_exports()["latest"]["state"], "error")
        self.assertFalse(MushafExport.objects.exists())
        self.assertEqual(self.list_stored_files(), [])

    def test_a_copy_that_cannot_be_saved_leaves_the_old_one_and_no_files(self):
        self.export()
        before = self.list_stored_files()
        with mock.patch("api.services.exports.copies.put_copy_in_place", side_effect=RuntimeError("no database")):
            self.assertEqual(self.export()["state"], "error")
        self.assertEqual(self.list_stored_files(), before)
        self.assertEqual(MushafExport.objects.count(), 1)

    def test_deleting_the_mushaf_deletes_its_copies(self):
        self.export()
        mushaf_service.delete_mushaf(self.mushaf.id, user=default_user())
        self.assertFalse(MushafExport.objects.exists())
        self.assertEqual(self.list_stored_files(), [])


class DeleteCopyTests(LineExportTestCase):
    def delete(self, copy: MushafExport, *, client: Client | None = None) -> int:
        return (client or self.client).delete(self.url(f"exports/{copy.id}")).status_code

    def test_the_owner_deletes_one_copy_and_everything_else_stays(self):
        self.export()
        self.choose(line_png_size="tight_uniform")
        self.export()
        kept, unwanted = list_export_copies(self.mushaf)
        self.assertEqual((kept.line_png_size, unwanted.line_png_size), ("tight_uniform", "box"))
        self.assertEqual(self.delete(unwanted), 204)
        self.assertEqual(MushafExport.objects.get(), kept)
        self.assertEqual(sorted(self.list_stored_files()), sorted([kept.lines_zip.name, kept.data_zip.name]))
        for line in Line.objects.filter(page__mushaf=self.mushaf):
            self.assertTrue(line.line_png.storage.exists(line.line_png.name))
        self.assertEqual(self.delete(unwanted), 404)

    def test_with_its_last_copy_gone_the_mushaf_can_be_exported_again(self):
        self.export()
        self.assertEqual(self.delete(MushafExport.objects.get()), 204)
        self.assertEqual(self.list_stored_files(), [])
        self.assertTrue(self.list_exports("gallery")["visitor_can_export"])
        self.assertEqual(self.export()["state"], "completed")

    def test_nobody_but_the_owner_deletes_a_copy(self):
        self.export()
        copy = MushafExport.objects.get()
        stranger = Client()
        stranger.force_login(make_user("stranger@example.com"))
        self.assertEqual(self.delete(copy, client=self.visitor), 401)
        self.assertEqual(self.delete(copy, client=stranger), 404)
        # Nor through another mushaf, one that is theirs.
        own = Mushaf.objects.create(
            owner=User.objects.get(email="stranger@example.com"),
            name="Own",
            pdf_sha256="x",
            pdf_page_count=1,
            last_quran_pdf_page=1,
        )
        self.assertEqual(stranger.delete(f"/api/mushafs/{own.id}/exports/{copy.id}").status_code, 404)
        self.assertEqual(MushafExport.objects.get(), copy)
        self.assertEqual(len(self.list_stored_files()), 2)


class OutdatedCopyTests(LineExportTestCase):
    def is_outdated(self) -> bool:
        cache.clear()  # the version is remembered for some seconds
        return self.list_exports()["copies"][0]["is_outdated"]

    def test_a_copy_is_older_than_the_edits_made_after_it(self):
        self.export()
        self.assertFalse(self.is_outdated())
        self.page.lines.get().erase_strokes.create(brush_size=10, points=[[120, 120]])
        self.assertTrue(self.is_outdated())
        self.export()
        self.assertFalse(self.is_outdated())

    def test_exporting_a_line_image_or_saving_a_row_unchanged_is_no_edit(self):
        version = compute_source_version(self.mushaf)
        self.client.post(self.url("pages/1/export-lines"), {}, content_type="application/json")
        self.page.lines.get().save()
        self.assertEqual(compute_source_version(self.mushaf), version)
        self.page.lines.update(bbox_h=51)
        self.assertNotEqual(compute_source_version(self.mushaf), version)

    def test_an_edit_made_while_the_export_runs_marks_its_copy(self):
        cut = line_export.cut_page_lines

        def edit_after_page_one(mushaf, page, size):
            cut_page = cut(mushaf, page, size)
            Line.objects.filter(page=self.page).update(bbox_h=40)
            return cut_page

        with mock.patch("api.services.jobs.kinds.line_export.cut_page_lines", side_effect=edit_after_page_one):
            self.export()
        self.assertTrue(self.is_outdated())


class ExportBesideOtherJobsTests(LineExportTestCase):
    def test_an_export_holds_neither_the_mushaf_nor_its_users_job_slot(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            self.export()
        self.assertIsNone(refuse_if_mushaf_has_active_job(self.mushaf.id))
        with override_settings(MAX_ACTIVE_JOBS_PER_USER=1):
            self.assertIsNone(refuse_if_user_has_too_many_jobs(default_user()))
            # A calibration job beside it changes neither: another export still starts.
            create_job_row(self.mushaf, user=default_user(), kind=ProcessJobKindChoices.CALIBRATION_BATCH)
        with override_settings(JOB_WORKER_SLOTS=3):
            self.assertEqual(self.export(reviewed_only=True)["state"], "completed")

    def test_the_same_export_asked_for_twice_is_one_job(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            first, second = self.export(), self.export()
            self.assertEqual(first["id"], second["id"])
            self.assertNotEqual(self.export(reviewed_only=True)["id"], first["id"])
            self.choose(line_png_dpi=200)
            self.export(expect=429)
        self.assertEqual(self.list_exports()["running"][0]["id"], first["id"])

    def test_detection_cancels_the_mushafs_exports(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            export = self.export()
        with (
            mock.patch("api.services.processing.preflight"),
            mock.patch("api.services.jobs.kinds.detection.dispatch_job", side_effect=lambda job, **_: job),
        ):
            start_detection_job(self.mushaf, {"page_range_start": 1, "page_range_end": 2}, user=default_user())
        self.assertEqual(ProcessJob.objects.get(pk=export["id"]).state, "cancelled")
        self.export(expect=409)

    def test_an_export_cancelled_on_the_way_stores_no_copy_and_keeps_the_old_one(self):
        self.export(reviewed_only=True)
        old = MushafExport.objects.get()
        cut = line_export.cut_page_lines

        def cancel_during_page_two(mushaf, page, size):
            if page.page_number == 2:
                cancel_exports_of_mushaf(mushaf.id)
            return cut(mushaf, page, size)

        with mock.patch("api.services.jobs.kinds.line_export.cut_page_lines", side_effect=cancel_during_page_two):
            self.assertEqual(self.export()["state"], "cancelled")
        self.assertEqual(MushafExport.objects.get(), old)
        self.assertEqual(len(self.list_stored_files()), 2)

    def test_the_owner_cancels_one_export_by_its_id(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            export = self.export()
        cancel_url = self.url(f"exports/{export['id']}/cancel")
        self.assertEqual(self.visitor.post(cancel_url).status_code, 401)
        self.assertEqual(self.client.post(cancel_url).json()["state"], "cancelled")
        self.assertEqual(self.client.post(cancel_url).status_code, 404)

    def test_an_export_given_up_on_stops_and_stores_nothing(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            export = self.export()
        cut = line_export.cut_page_lines

        def lose_the_heartbeat(mushaf, page, size):
            record_job_outcome(export["id"], "interrupted")
            return cut(mushaf, page, size)

        with mock.patch("api.services.jobs.kinds.line_export.cut_page_lines", side_effect=lose_the_heartbeat):
            execute_job(export["id"], "test")
        self.assertEqual(ProcessJob.objects.get(pk=export["id"]).state, "interrupted")
        self.assertFalse(MushafExport.objects.exists())


class VisitorExportTests(LineExportTestCase):
    def test_a_visitor_makes_the_first_copy_of_the_reviewed_pages_for_everyone(self):
        self.assertTrue(self.list_exports("gallery")["visitor_can_export"])
        self.export_as_visitor(dpi=150, size="uniform")
        [copy] = self.list_exports("gallery")["copies"]
        self.assertEqual((copy["line_png_dpi"], copy["line_png_size"], copy["page_count"]), (150, "uniform", 1))
        self.assertIsNone(MushafExport.objects.get().requested_by)

    def test_a_visitors_export_changes_nothing_of_the_owners(self):
        self.export_as_visitor()
        self.assertFalse(Line.objects.filter(page__mushaf=self.mushaf, line_png__gt="").exists())
        self.assertFalse(ActivityEvent.objects.filter(type=ActivityTypeChoices.LINES_EXPORTED).exists())
        self.mushaf.refresh_from_db()
        self.assertEqual((self.mushaf.line_png_size, self.mushaf.line_png_dpi), ("box", 300))

    def test_a_visitor_adds_a_copy_in_other_settings_and_replaces_none(self):
        self.export()
        owners = MushafExport.objects.get()
        Line.objects.filter(page=self.page).update(bbox_h=40)  # the owner's copy is now an old one
        self.assertTrue(self.list_exports("gallery")["visitor_can_export"])
        self.export_as_visitor(dpi=300, size="box", expect=409)
        self.export_as_visitor(dpi=300, size="tight_uniform")
        self.assertEqual(
            [(copy.line_png_size, copy.page_count) for copy in list_export_copies(self.mushaf)],
            [("tight_uniform", 1), ("box", 2)],
        )
        self.assertTrue(MushafExport.objects.filter(pk=owners.pk).exists())

    def test_visitors_share_one_running_export_of_the_same_settings(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            first = self.export_as_visitor()
            self.assertEqual(self.export_as_visitor()["id"], first["id"])
            second = self.export_as_visitor(dpi=300)
        running = self.list_exports("gallery")["running"]
        self.assertEqual([job["id"] for job in running], [first["id"], second["id"]])

    def test_a_visitor_waits_for_the_owners_running_export_of_the_same_settings(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            self.export()
            self.export_as_visitor(dpi=300, size="box", expect=409)
            self.export_as_visitor(dpi=150, size="box")

    @override_settings(MAX_VISITOR_EXPORTS=0)
    def test_visitors_export_nothing_where_that_is_switched_off(self):
        self.assertFalse(self.list_exports("gallery")["visitor_can_export"])
        self.export_as_visitor(expect=403)

    @override_settings(MAX_VISITOR_EXPORTS=1)
    def test_all_visitors_together_have_a_limit(self):
        other = Mushaf.objects.create(
            owner=make_user("other@example.com"), name="Other", pdf_sha256="x", pdf_page_count=1, last_quran_pdf_page=1
        )
        ProcessJob.objects.create(
            mushaf=other,
            kind=ProcessJobKindChoices.LINE_EXPORT,
            params={"for_visitor": True},
            page_range_start=1,
            page_range_end=1,
        )
        self.export_as_visitor(expect=429)

    def test_a_copy_the_owner_made_meanwhile_is_kept(self):
        with mock.patch(LEAVE_QUEUED, side_effect=lambda job, **_: job):
            visitors = self.export_as_visitor(dpi=300, size="box")
        self.export()
        owners = MushafExport.objects.get()
        execute_job(visitors["id"], "test")
        self.assertEqual(ProcessJob.objects.get(pk=visitors["id"]).state, "completed")
        self.assertEqual(MushafExport.objects.get(), owners)
        self.assertEqual(sorted(self.list_stored_files()), sorted([owners.lines_zip.name, owners.data_zip.name]))

    def test_a_private_mushaf_is_not_found(self):
        self.choose(visibility=VisibilityChoices.PRIVATE)
        self.assertEqual(self.visitor.get(self.url("exports", "gallery")).status_code, 404)
        self.export_as_visitor(expect=404)

    def test_a_signed_in_stranger_cannot_reach_the_owners_endpoints(self):
        stranger = Client()
        stranger.force_login(make_user("stranger@example.com"))
        self.assertEqual(stranger.get(self.url("exports")).status_code, 404)
        self.assertEqual(stranger.post(self.url("exports"), {}, content_type="application/json").status_code, 404)


class DownloadLinkTests(LineExportTestCase):
    """The public links that name no copy: documented, so they keep working."""

    def test_they_lead_to_the_newest_copy_or_the_one_asked_for(self):
        self.assertEqual(self.visitor.get(self.url("lines.zip", "gallery")).status_code, 404)
        self.export()
        self.choose(line_png_dpi=200)
        self.export()
        by_dpi = {copy.line_png_dpi: copy for copy in list_export_copies(self.mushaf)}
        for base, client in (("gallery", self.visitor), ("mushafs", self.client)):
            for query, dpi in (({}, 200), ({"dpi": 300}, 300), ({"dpi": 200, "size": "box"}, 200)):
                response = client.get(self.url("lines.zip", base), query)
                self.assertRedirects(response, by_dpi[dpi].lines_zip.url, fetch_redirect_response=False)
                response = client.get(self.url("export.zip", base), query)
                self.assertRedirects(response, by_dpi[dpi].data_zip.url, fetch_redirect_response=False)
            self.assertEqual(client.get(self.url("export.zip", base), {"size": "tight"}).status_code, 404)
        self.assertEqual(self.visitor.get(self.url("lines.zip")).status_code, 401)


class MakeMissingExportsTests(LineExportTestCase):
    def run_command(self, *args: str) -> str:
        out = StringIO()
        call_command("make_missing_exports", *args, stdout=out, stderr=out)
        return out.getvalue()

    def test_it_exports_published_mushafs_without_a_copy_once(self):
        self.assertIn("1 pages", self.run_command("--dry-run"))
        self.assertFalse(MushafExport.objects.exists())
        self.run_command()
        self.assertEqual(MushafExport.objects.get().page_count, 1)
        self.assertFalse(Line.objects.filter(page__mushaf=self.mushaf, line_png__gt="").exists())
        self.assertIn("0 export(s)", self.run_command())

    def test_it_leaves_a_private_mushaf_alone(self):
        self.choose(visibility=VisibilityChoices.PRIVATE)
        self.run_command()
        self.assertFalse(MushafExport.objects.exists())


class KeepJobAliveTests(SimpleTestCase):
    def test_a_long_step_keeps_sending_heartbeats_until_it_ends(self):
        job_id = uuid.uuid4()
        with (
            mock.patch("api.services.jobs.keep_alive.record_job_progress") as heartbeat,
            mock.patch("api.services.jobs.keep_alive.SECONDS_BETWEEN_HEARTBEATS", 0.01),
        ):
            with keep_job_alive(job_id):
                time.sleep(0.2)
            sent = heartbeat.call_count
            time.sleep(0.05)
        self.assertGreater(sent, 1)
        self.assertEqual(heartbeat.call_count, sent)
        heartbeat.assert_called_with(job_id)
