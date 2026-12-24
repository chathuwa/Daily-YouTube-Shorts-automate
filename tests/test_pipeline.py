"""Exercise SQLite claims across real connections, with all network operations replaced."""
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from shorts import media, pipeline, youtube

CHANNEL = "UC_demo_channel"
VIDEO = "ShortDemo01"
ID = "SourceDemo1"
CHECKS = dict.fromkeys(pipeline.CHECKS, True)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = pipeline.Pipeline(self.root)
        self.addCleanup(self.app.close)
        self.day = pipeline.today()
        self.story = media.read(pipeline.ROOT/"examples"/"mars.json")
        self.story["day"] = self.story["review"]["checked_on"] = self.day
        self.story["source_video_id"] = ID
        self.enterContext(patch.dict(os.environ, {"YOUTUBE_API_KEY": "offline"}))
        self.channels = self.enterContext(patch.object(youtube, "channels", return_value=[{"id": CHANNEL}]))
        self.remote = self.enterContext(patch.object(youtube, "video_status", return_value={
            "channel_id": CHANNEL, "privacy": "private", "processing": "succeeded", "made_for_kids": False}))
        self.upload = self.enterContext(patch.object(youtube, "upload_private", return_value=VIDEO))
        self.public = self.enterContext(patch.object(youtube, "make_public"))
        self.sources = self.enterContext(patch.object(pipeline.evidence, "check_sources"))
        self.trends = self.enterContext(patch.object(youtube, "collect_trends", return_value=[
            {"video_id": ID, "title": "Mars", "url": f"https://www.youtube.com/watch?v={ID}",
             "channel": "Demo", "observed_on": self.day, "region": "IN",
             "published_at": datetime.now(timezone.utc).isoformat()}]))
        self.app.start()

    def packet(self, trial=False):
        day = "trial" if trial else self.day
        folder = self.app.folder(day)
        folder.mkdir(exist_ok=True)
        for item in media.OUTPUTS:
            (folder/item).write_bytes(b"fixture")
        story = self.story.copy()
        if trial:
            story.pop("source_video_id")
        media.save(folder/"story.json", story)
        media.save(folder/"upload.json", media.metadata(story))
        value = media.digest(folder, media.OUTPUTS)
        self.app._transition(day, ["draft"], "rendered", digest=value)
        return value

    def launch(self):
        self.app.select(CHANNEL, False)
        value = self.packet(True)
        self.app.review("trial", value, CHECKS)
        self.upload.return_value = "TrialDemo01"
        self.app.deliver("trial")
        self.app.confirm("TrialDemo01", True)
        self.app.mode("public")
        self.upload.return_value = VIDEO
        self.upload.reset_mock()

    def approve(self):
        self.app.review(self.day, self.packet(), CHECKS)

    def test_trial_forced_private_and_once(self):
        with self.assertRaises(ValueError):
            self.app.mode("public")
        self.launch()
        self.assertEqual("private", self.app.deliver("trial")["state"])
        self.public.assert_not_called()
        self.upload.assert_not_called()
        self.app.select(CHANNEL, True)
        self.assertIsNone(self.app.settings["confirmed"])
        self.assertEqual("draft", self.app.job("trial")["state"])
        self.app.select(CHANNEL, False)
        self.assertEqual("TrialDemo01", self.app.job("trial")["video_id"])

    def test_repeated_start_and_publish_in_new_process(self):
        self.launch()
        self.approve()
        job = self.app.deliver(self.day)
        self.assertEqual("published", job["state"])
        other = pipeline.Pipeline(self.root)
        self.addCleanup(other.close)
        self.assertEqual(job, other.start())
        self.assertEqual(VIDEO, other.deliver(self.day)["video_id"])
        self.assertEqual(self.app.covered()[0]["source_video_id"], ID)
        self.trends.assert_called_once()
        self.upload.assert_called_once()
        self.public.assert_called_once_with(VIDEO, CHANNEL, False)

    def test_concurrent_attempt_observes_durable_claim(self):
        self.launch()
        self.approve()
        other = pipeline.Pipeline(self.root)
        self.addCleanup(other.close)

        def inspect_claim(*args):
            self.assertEqual(other.deliver(self.day)["state"], "uploading")
            return VIDEO

        self.upload.side_effect = inspect_claim
        self.app.deliver(self.day)
        self.upload.assert_called_once()

    def test_timeout_does_not_repeat(self):
        self.launch()
        self.approve()
        self.upload.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.app.deliver(self.day)
        self.assertEqual(self.app.deliver(self.day)["state"], "unknown")
        self.upload.assert_called_once()
        self.public.assert_not_called()

    def test_missing_review_and_changed_inputs(self):
        self.launch()
        value = self.packet()
        for invalid in ({"sound": False}, {"muted": False}, {"facts": False}):
            with self.assertRaises(ValueError):
                self.app.review(self.day, value, CHECKS | invalid)
        self.app.review(self.day, value, CHECKS)
        (self.app.folder(self.day)/"captions.srt").write_text("changed", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "files changed"):
            self.app.deliver(self.day)
        self.upload.assert_not_called()

    def test_source_failure_or_pause_cannot_upload(self):
        self.launch()
        self.approve()
        self.app.pause(True)
        with self.assertRaisesRegex(ValueError, "paused"):
            self.app.deliver(self.day)
        self.app.pause(False)
        self.sources.side_effect = ValueError("unsupported claim")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.app.deliver(self.day)
        self.app.hold(self.day, "evidence disappeared")
        self.assertEqual(self.app.deliver(self.day)["state"], "held")
        self.upload.assert_not_called()
        self.public.assert_not_called()

    def test_processing_hold_and_pause_block_publication(self):
        self.launch()
        self.approve()
        self.remote.return_value["processing"] = "processing"
        self.assertEqual("processing", self.app.deliver(self.day)["state"])
        self.remote.return_value["processing"] = "succeeded"
        self.app.pause(True)
        with self.assertRaisesRegex(ValueError, "paused"):
            self.app.finish(self.day)
        self.app.pause(False)
        self.app.hold(self.day, "Needs review")
        self.assertEqual(self.app.finish(self.day)["state"], "held")
        self.upload.assert_called_once()
        self.public.assert_not_called()

    def test_wrong_remote_channel_never_goes_public(self):
        self.launch()
        self.approve()
        self.remote.return_value["channel_id"] = "other"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.app.deliver(self.day)
        self.public.assert_not_called()
        self.assertEqual(self.app.job(self.day)["video_id"], VIDEO)

    def test_unverified_or_stale_story(self):
        self.story["review"]["uncertainties"] = ["primary reporting conflicts"]
        self.packet()
        with self.assertRaisesRegex(ValueError, "uncertainties"):
            self.app.prepare(self.day)
        self.assertEqual("rendered", self.app.deliver(self.day)["state"])
        self.upload.assert_not_called()

    def test_no_promotion_of_preview_even_after_launch(self):
        self.launch()
        self.approve()
        self.app._transition(self.day, ["approved"], "approved", visibility="preview")
        self.assertEqual("approved", self.app.deliver(self.day)["state"])
        self.upload.assert_not_called()

    def test_restore_draft_from_db(self):
        target = self.app.folder(self.day)/"selection.json"
        target.unlink()
        self.app.start()
        self.assertEqual(media.read(target)["ranked"][0]["video_id"], ID)
        self.trends.assert_called_once()
