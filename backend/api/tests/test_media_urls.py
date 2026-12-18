"""Tests for api.services.media_urls."""

from datetime import UTC, datetime

from django.test import SimpleTestCase

from api.services.media_urls import build_media_url, build_versioned_media_url


class MediaUrlTests(SimpleTestCase):
    def test_an_empty_field_has_no_url(self):
        self.assertIsNone(build_media_url(""))
        self.assertIsNone(build_media_url(None))
        self.assertIsNone(build_versioned_media_url("", datetime.now(tz=UTC)))

    def test_the_url_is_under_media(self):
        self.assertEqual(build_media_url("pdfs/abc.pdf"), "/media/pdfs/abc.pdf")

    def test_the_version_is_the_change_time_in_milliseconds(self):
        changed = datetime(2026, 12, 13, 10, 0, 0, 123456, tzinfo=UTC)
        self.assertEqual(
            build_versioned_media_url("mushafs/a/lines/page-0001/line-01.png", changed),
            f"/media/mushafs/a/lines/page-0001/line-01.png?v={int(changed.timestamp() * 1000)}",
        )
