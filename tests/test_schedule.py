from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shorts import schedule, media


class LocalRunTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root/"DAILY.md").write_text("Run test workflow", encoding="utf-8")
        self.enterContext(patch.object(schedule, "ROOT", self.root))
        self.app = self.enterContext(patch.object(schedule, "Pipeline")).return_value
        self.command = self.enterContext(patch.object(schedule.subprocess, "run"))
        self.enterContext(patch.object(schedule, "codex_path", return_value="codex.exe"))
        self.command.return_value.returncode = 0
        self.app.settings = {"mode": "draft"}

    def test_completed_and_paused_runs_need_no_agent(self):
        for state in ("approved", "published", "private", "skipped", "paused", "held", "unknown"):
            self.app.start.return_value = {"state": state}
            self.assertEqual(schedule.run(), 0)
        self.command.assert_not_called()

    def test_draft_runs_local_codex_once(self):
        self.app.start.return_value = {"state": "draft"}
        self.app.job.return_value = {"state": "approved", "visibility": "preview"}
        self.assertEqual(schedule.run(), 0)
        self.command.assert_called_once()
        args, options = self.command.call_args
        self.assertIn("workspace-write", args[0])
        self.assertEqual(options["cwd"], self.root)
        self.assertEqual(options["input"], b"Run test workflow")

    def test_unfinished_job_is_visible(self):
        self.app.start.return_value = {"state": "draft"}
        self.app.job.return_value = {"state": "draft"}
        self.assertNotEqual(schedule.run(), 0)
        result = media.read(next((self.root/"data"/"logs").glob("*.json")))
        self.assertEqual(result["exit_code"], 1)
