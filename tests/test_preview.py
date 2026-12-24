"""Public preview fixtures. No network, videos or player embeds."""

import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from shorts import preview


DAY = "2027-01-01"
KEY = "Ab1_5cD7-90"
WATCH = f"https://www.youtube.com/watch?v={KEY}"
TOP = f"""
<strong class="a10l-live-when__main">As of Friday, January 01, 2027 at 3:30 AM ET</strong>
<div class="a10l-live-nf"><h3><span>1.</span> Sky - explained</h3>
<a href="{WATCH}" data-yt="{KEY}"></a>
<dt>Channel</dt><dd>Example &amp; Co</dd><dt>Posted</dt><dd>December 31</dd></div>"""
CHART = f"""
<strong>Videos trending in United Kingdom | 2027-01-01 03:40 EST</strong>
<table id="trendingcountry">
<a href="https://youtu.be/{KEY}" target="_blank">Sky – explained</a></table>"""


class Today(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2027, 1, 1, 9, 0, tzinfo=tz)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(preview, "datetime", Today))
        self.get = self.enterContext(patch.object(preview.requests, "get", side_effect=self._respond))
        self.top = TOP
        self.chart = CHART
        self.verified = {"title": "Sky – explained", "author_name": "Example & Co",
                         "type": "video", "provider_name": "YouTube"}

    def _respond(self, url, **kwargs):
        self.assertFalse(kwargs["allow_redirects"])
        if url == preview._OEMBED:
            self.assertEqual(kwargs["params"], {"url": WATCH, "format": "json"})
            response = Mock(status_code=200, headers={"Content-Type": "application/json"})
            response.json.return_value = self.verified
            return response
        if url == preview._TOP:
            text = self.top
        else:
            self.assertTrue(url.startswith("https://kworb.net/youtube/trending/"))
            text = self.chart.replace("United Kingdom", "Canada") if url.endswith("/ca.html") else self.chart
        return Mock(content=text.encode(), headers={"Content-Type": "text/html"}, status_code=200)

    def test_regions_must_match_their_headings_and_one_confirmation_serves_both(self):
        rows = preview.discover(DAY)
        self.assertEqual([r["region"] for r in rows], ["GB", "CA"])
        self.assertEqual(rows[0]["date_precision"], "day")
        self.assertEqual(rows[0]["published_at"], "2026-12-31T00:00:00-05:00")
        self.assertEqual(rows[0]["url"], WATCH)
        self.assertEqual(rows[0]["observed_on"], DAY)
        self.assertIn("/uk.html", rows[0]["index_url"])
        self.assertEqual(rows[0]["metadata_url"], preview._TOP)
        self.assertEqual(sum(c.args[0] == preview._OEMBED for c in self.get.call_args_list), 1)

    def test_stale_or_challenged_pages_and_old_videos_give_no_candidates(self):
        for self.top in [TOP.replace("3:30 AM", "3:30 PM"), TOP.replace("December 31", "December 28"),
                         TOP.replace("January 01", "January 02"), "<title>Just a moment...</title>" + TOP]:
            self.assertEqual(preview.discover(DAY), [])
        self.top = TOP
        for self.chart in [CHART.replace(DAY, "2026-12-29"), CHART.replace("Sky", "Mist"),
                           CHART.replace("03:40", "05:00"), "verify you are human" + CHART]:
            self.assertEqual(preview.discover(DAY), [])
        self.assertNotIn(preview._OEMBED, [c.args[0] for c in self.get.call_args_list])

    def test_oembed_must_match_title_author_and_provider(self):
        for field in self.verified:
            with patch.dict(self.verified, {field: "wrong"}):
                self.assertEqual(preview.discover(DAY), [])

    def test_rejects_a_different_day_and_skips_unreachable_index(self):
        with self.assertRaises(ValueError):
            preview.discover("2026-12-31")
        self.get.assert_not_called()
        self.get.side_effect = preview.requests.Timeout
        self.assertEqual(preview.discover(DAY), [])
