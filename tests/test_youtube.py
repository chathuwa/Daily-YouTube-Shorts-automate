"""Offline adapter tests. A temporary directory isolates even the OAuth token."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from shorts import youtube as yt


VIDEO = "ABcDeFGhI_9"
CHANNEL = "UC" + "a" * 22
CHANNELS = {"items": [{"id": CHANNEL, "snippet": {"title": "My channel"}}]}
META = {"title": "What changed?", "description": "Sources linked below."}
LOCATION = yt.UPLOAD + "?upload_id=secret"


def response(body=None, code=200, **headers):
    obj = Mock(status_code=code, headers=headers)
    obj.json.return_value = body
    return obj


def video(channel=CHANNEL, processing="succeeded", **overrides):
    status = {"privacyStatus": "private", "uploadStatus": "processed",
              "selfDeclaredMadeForKids": False, "madeForKids": False,
              "embeddable": True, "publicStatsViewable": True, "license": "youtube"}
    status.update(overrides)
    return response({"items": [{
        "id": VIDEO, "snippet": {"channelId": channel}, "status": status,
        "processingDetails": {"processingStatus": processing},
    }]})


class YouTubeTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clip = folder / "clip.mp4"
        self.clip.write_bytes(b"mock-video")
        self.enterContext(patch.object(yt, "TOKEN", folder / "token.json"))
        self.enterContext(patch.object(yt, "CLIENT", folder / "client_secret.json"))
        self.enterContext(patch.dict(os.environ, YOUTUBE_API_KEY=""))
        self.http = self.enterContext(patch.object(yt.requests, "request"))
        self.load_auth = yt._auth
        self.auth = self.enterContext(patch.object(yt, "_auth", return_value={"Authorization": "Bearer mock"}))

    @patch.object(yt.Credentials, "refresh", autospec=True)
    def test_background_auth_refreshes_without_sign_in_and_redacts_errors(self, refresh):
        yt.TOKEN.write_text('{"token":"expired","refresh_token":"mock","client_id":"mock",'
                            '"client_secret":"demo","expiry":"2000-01-01T01:00:00Z"}')
        refresh.side_effect = RuntimeError("sensitive detail")
        with self.assertRaises(yt.YouTubeError) as cm:
            self.load_auth()
        self.assertNotIn("sensitive", str(cm.exception))
        self.assertIn("expired", yt.TOKEN.read_text())
        refresh.side_effect = lambda creds, request: setattr(creds, "token", "renewed")
        self.assertEqual(self.load_auth(), {"Authorization": "Bearer renewed"})
        self.assertIn("renewed", yt.TOKEN.read_text())

    def test_collect_per_region_without_oauth(self):
        os.environ["YOUTUBE_API_KEY"] = "mock-key"
        self.http.return_value = response({"items": [{"id": VIDEO, "snippet": {
            "title": "The video", "publishedAt": "2026-12-24T01:02:03Z", "channelTitle": "News",
        }}]})
        items = yt.collect_trends(["us", "US", "GB"], "2026-12-24", 12)
        self.assertEqual([i["region"] for i in items], ["US", "GB"])
        self.assertEqual(items[0]["url"], f"https://www.youtube.com/watch?v={VIDEO}")
        self.assertEqual(items[0]["observed_on"], "2026-12-24")
        self.assertEqual(items[0]["channel"], "News")
        self.auth.assert_not_called()
        for request, item in zip(self.http.call_args_list, items):
            self.assertEqual(request.kwargs["headers"], {"X-Goog-Api-Key": "mock-key"})
            params = request.kwargs["params"]
            self.assertEqual(params["chart"], "mostPopular")
            self.assertEqual(params["regionCode"], item["region"])
            self.assertEqual(params["maxResults"], 12)

    def test_collect_falls_back_to_existing_oauth(self):
        with self.assertRaises(yt.YouTubeError):
            yt.collect_trends(["LK"], "2026-12-24")
        yt.TOKEN.touch()
        self.http.return_value = response({"items": []})
        self.assertEqual(yt.collect_trends(["LK"], "2026-12-24"), [])
        self.auth.assert_called_once()

    @patch.object(yt.InstalledAppFlow, "from_client_secrets_file")
    def test_oauth_requires_offline_access_and_exactly_one_channel(self, flow):
        yt.CLIENT.touch()
        credentials = flow.return_value.run_local_server.return_value
        credentials.granted_scopes = yt.SCOPES
        credentials.to_json.return_value = '{"token":"mock"}'
        credentials.refresh_token = None
        with self.assertRaises(yt.YouTubeError):
            yt.oauth_connect()
        credentials.refresh_token = "mock"
        self.http.return_value = response({"items": []})
        with self.assertRaises(yt.YouTubeError):
            yt.oauth_connect()
        self.assertFalse(yt.TOKEN.exists())
        self.http.return_value = response(CHANNELS)
        self.assertEqual(yt.oauth_connect(), [{"id": CHANNEL, "title": "My channel"}])
        self.assertEqual(yt.TOKEN.read_text(), '{"token":"mock"}')

    def test_upload_pins_identity_and_ignores_visibility_in_metadata(self):
        self.http.side_effect = [response(CHANNELS), response(Location=LOCATION), response({"id": VIDEO})]
        metadata = {**META, "privacyStatus": "public", "publishAt": "tomorrow"}
        self.assertEqual(yt.upload_private(self.clip, metadata, CHANNEL, False), VIDEO)
        check, start, put = self.http.call_args_list
        self.assertEqual(check.kwargs["params"]["mine"], "true")
        self.assertEqual(start.args, ("POST", yt.UPLOAD))
        self.assertEqual(start.kwargs["json"]["status"], {
            "privacyStatus": "private", "selfDeclaredMadeForKids": False,
        })
        self.assertEqual(start.kwargs["headers"]["X-Upload-Content-Length"], "10")
        self.assertEqual(put.args, ("PUT", LOCATION))
        self.assertFalse(put.kwargs["allow_redirects"])
        self.auth.assert_called_once()

    def test_upload_rejects_missing_audience_wrong_channel_and_unsafe_destinations(self):
        with self.assertRaises(yt.YouTubeError):
            yt.upload_private(self.clip, META, CHANNEL, None)
        self.http.assert_not_called()
        self.http.return_value = response(CHANNELS)
        with self.assertRaises(yt.YouTubeError):
            yt.upload_private(self.clip, META, "wrong", False)
        self.http.assert_called_once()
        for url in ["", "http://www.googleapis.com/upload/youtube/v3/videos", "https://example.org"]:
            self.http.reset_mock()
            self.http.side_effect = [response(CHANNELS), response(Location=url)]
            with self.assertRaises(yt.YouTubeError):
                yt.upload_private(self.clip, META, CHANNEL, True)
            self.assertEqual(self.http.call_count, 2)

    def test_lost_response_does_not_retry_or_expose_location(self):
        self.http.side_effect = [
            response(CHANNELS), response(Location=LOCATION), yt.requests.Timeout(LOCATION),
        ]
        with self.assertRaises(yt.YouTubeError) as cm:
            yt.upload_private(self.clip, META, CHANNEL, False)
        self.assertNotIn("secret", str(cm.exception))
        self.assertEqual(self.http.call_count, 3)

    def test_api_error_does_not_echo_private_response_or_follow_redirects(self):
        for code in (308, 401, 403, 503):
            self.http.return_value = response({"error": "sensitive"}, code=code)
            with self.assertRaisesRegex(yt.YouTubeError, str(code)) as cm:
                yt.channels()
            self.assertNotIn("sensitive", str(cm.exception))
            self.assertFalse(self.http.call_args.kwargs["allow_redirects"])

    def test_recheck_all_conditions_before_publish(self):
        for bad in (video(channel="wrong"), video(processing="processing"), video(uploadStatus="failed"),
                    video(madeForKids=True), video(privacyStatus="public"), video(publishAt="tomorrow"),
                    video(madeForKids=True, selfDeclaredMadeForKids=True), response({"items": []})):
            with self.subTest(bad=bad):
                self.http.reset_mock()
                self.http.side_effect = [response(CHANNELS), bad]
                with self.assertRaises(yt.YouTubeError):
                    yt.make_public(VIDEO, CHANNEL, False)
                self.assertEqual([c.args[0] for c in self.http.call_args_list], ["GET", "GET"])

    def test_update_only_existing_video_status_and_confirm(self):
        self.http.side_effect = [
            video(), response(CHANNELS), video(),
            response({"id": VIDEO, "status": {"privacyStatus": "public"}}),
        ]
        self.assertEqual(yt.video_status(VIDEO), {
            "channel_id": CHANNEL, "privacy": "private", "processing": "succeeded", "made_for_kids": False,
        })
        yt.make_public(VIDEO, CHANNEL, False)
        update = self.http.call_args
        self.assertEqual(update.args, ("PUT", f"{yt.DATA}/videos"))
        self.assertEqual(update.kwargs["params"], {"part": "status"})
        self.assertEqual(update.kwargs["json"]["id"], VIDEO)
        self.assertTrue(update.kwargs["json"]["status"]["embeddable"])
        self.assertEqual(update.kwargs["json"]["status"]["privacyStatus"], "public")
        self.http.side_effect = [response(CHANNELS), video(), response({"id": VIDEO, "status": {}})]
        with self.assertRaises(yt.YouTubeError):
            yt.make_public(VIDEO, CHANNEL, False)

    def test_reports_preserve_zero_missing_values_and_replays(self):
        self.http.side_effect = [
            response({"columnHeaders": [{"name": k} for k in ["shares", "views", "averageViewPercentage"]],
                      "rows": [[0, 264, 72.5]]}),
            response({"columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
                      "rows": [[0.01, 1.3], [0.1, 1.05], [1, 0.2]]}),
        ]
        results = yt.analytics(VIDEO, "2026-12-01", "2026-12-07")
        self.assertEqual(results, {"views": 264, "shares": 0, "average_view_percentage": 72.5,
                                   "opening_retention": 105.0})
        self.assertEqual(self.http.call_args.kwargs["params"]["filters"], f"video=={VIDEO}")
        self.http.side_effect = [response({}), response({})]
        missing = yt.analytics(VIDEO, "2026-12-01", "2026-12-07")
        self.assertEqual(missing, dict.fromkeys(results))
