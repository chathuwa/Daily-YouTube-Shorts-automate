"""Exercise the dashboard over loopback using temporary files and a fake Windows task."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from shorts import dashboard, media
from shorts.pipeline import Pipeline


DAY = "2026-12-24"


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.schedule = self.enterContext(patch.object(dashboard, "_windows_task",
                                                       return_value=(True, "18:00")))
        self.install = self.enterContext(patch.object(dashboard.schedule, "install"))
        self.server = self.enterContext(dashboard.Studio(root=self.root, port=0))
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def fill(self):
        with closing(Pipeline(self.root)) as app:
            app.db.execute("INSERT INTO jobs(day, state, visibility) VALUES(?, 'approved', 'preview')",
                           (DAY,))
            app.db.commit()
        self.folder = self.root/"output"/DAY
        self.folder.mkdir(parents=True)
        (self.folder/"short.mp4").write_bytes(b"0123456789")
        (self.folder/"captions.srt").write_text("demo", encoding="utf8")
        media.save(self.folder/"story.json", {"title": "Why is Mars red?"})
        media.save(self.folder/"render.json", {"duration": 26})
        media.save(self.folder/"trends.json", [{}, {}])
        media.save(self.folder/"selection.json", {"ranked": [{"regions": ["US", "GB"]}]})
        logs = self.root/"data"/"logs"
        logs.mkdir()
        media.save(logs/(DAY+".json"), {"day": DAY, "job": {"state": "approved"},
                                         "exit_code": 0, "extra": "hidden"})
        (self.root/".secrets").mkdir()
        media.save(self.root/".secrets"/"token.json", {"token": "hidden"})

    def request(self, path, method="GET", headers=None, body=None):
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)) as conn:
            conn.request(method, path, body=body, headers=headers or {})
            res = conn.getresponse()
            payload = res.read()
            if res.headers.get_content_type() == "application/json" and payload:
                payload = json.loads(payload)
            return res.status, res.headers, payload

    def post(self, body, key="request-001", headers=None):
        fields = {"Content-Type": "application/json", "Origin": self.origin,
                  "X-CSRF-Token": self.server.csrf, "Idempotency-Key": key}
        return self.request("/api/settings", "POST", fields | (headers or {}), json.dumps(body))

    def test_open_reuses_only_the_same_project(self):
        self.enterContext(patch.object(dashboard.sys, "argv", [
            "shorts.dashboard", "--open", "--port", str(self.server.server_port)]))
        browser = self.enterContext(patch.object(dashboard.webbrowser, "open"))
        with patch.object(dashboard, "ROOT", self.root):
            dashboard.main()
        browser.assert_called_once_with(self.origin+"/")
        with patch.object(dashboard, "ROOT", self.root/"other"):
            with self.assertRaises(SystemExit):
                dashboard.main()
        browser.assert_called_once()

    def test_pythonw_without_console(self):
        self.enterContext(patch.object(dashboard.sys, "argv", ["shorts.dashboard", "--port", "0"]))
        self.enterContext(patch.object(dashboard.sys, "stdout", None))
        self.enterContext(patch.object(dashboard.sys, "stderr", None))
        with patch.object(dashboard.Studio, "serve_forever") as listen:
            dashboard.main()
            listen.assert_called_once()

    def test_empty_and_partially_written_inputs(self):
        code, _, snapshot = self.request("/api/studio")
        self.assertEqual(code, 200)
        self.assertEqual(snapshot["jobs"], [])
        self.assertFalse(snapshot["connected"])
        self.assertEqual(snapshot["weekly"], None)
        self.assertFalse((self.root/"data").exists(), "Reading a new checkout must not create a database")
        self.fill()
        (self.folder/"render.json").write_text("{", encoding="utf8")
        code, _, snapshot = self.request("/api/studio")
        self.assertEqual(code, 200)
        self.assertIsNone(snapshot["jobs"][0]["render"])
        self.assertEqual(snapshot["jobs"][1]["files"], [])

    def test_studio_reads_only_dashboard_fields(self):
        self.fill()
        code, headers, snapshot = self.request("/api/studio")
        self.assertEqual(code, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(snapshot["csrf"], self.server.csrf)
        self.assertEqual(snapshot["time"], "18:00")
        self.assertTrue(snapshot["scheduled"])
        self.assertTrue(snapshot["connected"])
        self.assertEqual(snapshot["trendDay"], DAY)
        self.assertEqual(snapshot["observations"], 2)
        self.assertEqual(snapshot["ranked"][0]["regions"], ["US", "GB"])
        self.assertEqual([job["day"] for job in snapshot["jobs"]], [DAY, "trial"])
        self.assertEqual(snapshot["jobs"][0]["bytes"], 10)
        self.assertEqual(snapshot["jobs"][0]["title"], "Why is Mars red?")
        self.assertEqual(snapshot["activity"][0]["state"], "approved")
        self.assertNotIn("hidden", str(snapshot))
        self.assertNotIn(str(self.root), str(snapshot))

    def test_static_paths_and_disallowed_outputs(self):
        self.fill()
        web = self.root/"web"
        (web/"design").mkdir(parents=True)
        (web/"index.html").write_text("hello", encoding="utf8")
        (web/"design"/"tokens.css").write_text("body {}", encoding="utf8")
        self.assertEqual(self.request("/")[2], b"hello")
        self.assertEqual(self.request("/design/tokens.css?v=3")[1].get_content_type(), "text/css")
        for path in ("/.secrets/token.json", "/web/index.html", "/assets/../index.html",
                     "/files/../token.json", "/files/trial/%2e%2e%2fsecret", "/data/history.sqlite3",
                     "/files/trial/narration.dat", "/design/../index.html", "/files/weekly/report.json"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 404)

    def test_media_seek_and_download(self):
        self.fill()
        url = f"/files/{DAY}/short.mp4"
        self.assertEqual(self.request(url, "HEAD")[1]["Content-Length"], "10")
        code, headers, data = self.request(url, headers={"Range": "bytes=2-5"})
        self.assertEqual((code, data), (206, b"2345"))
        self.assertEqual(headers["Content-Range"], "bytes 2-5/10")
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        for part, expected in (("bytes=6-", b"6789"), ("bytes=-2", b"89"), ("bytes=8-99", b"89")):
            self.assertEqual(self.request(url, headers={"Range": part})[2], expected)
        for bad in ("bytes=10-", "bytes=-", "bytes=-0", "bytes=3-1", "bytes=2-3,6-8"):
            code, headers, _ = self.request(url, headers={"Range": bad})
            self.assertEqual(code, 416)
            self.assertEqual(headers["Content-Range"], "bytes */10")
        code, headers, data = self.request(f"/files/{DAY}/captions.srt?download=1")
        self.assertEqual((code, data), (200, b"demo"))
        self.assertIn("attachment", headers["Content-Disposition"])

    def test_control_is_local_and_protected(self):
        for bad in ({"Host": "example.net"}, {"Origin": "https://example.com"},
                    {"X-CSRF-Token": "invalid"}):
            self.assertEqual(self.post({"paused": True}, headers=bad)[0], 403)
        for bad in ({"Content-Type": "text/plain"}, {"Idempotency-Key": ""}):
            self.assertEqual(self.post({"paused": True}, headers=bad)[0], 400)
        for bad in ({"time": "24:00"}, {"time": "../"}, {"paused": "true"}, {"paused": 1},
                    {"mode": "public"}, {"paused": True, "connected": True}, {}, None, []):
            self.assertEqual(self.post(bad)[0], 400)
        self.assertFalse((self.root/"data").exists())
        self.install.assert_not_called()

    def test_save_pause_and_replay(self):
        self.fill()
        self.assertTrue(self.post({"paused": True})[2]["paused"])
        self.assertTrue(self.post({"paused": True})[2]["paused"])
        self.assertEqual(self.post({"paused": False})[0], 409)
        self.assertFalse(self.post({"paused": False}, "request-002")[2]["paused"])
        self.assertFalse(self.post({"paused": True})[2]["paused"], "A replay must not undo a later change")
        self.install.assert_not_called()

    def test_time_changes_only_once_and_failure_is_safe(self):
        self.fill()
        self.assertEqual(self.post({"time": "18:00"})[0], 200)
        self.install.assert_not_called()

        def replace(at):
            self.schedule.return_value = (True, at)

        self.install.side_effect = replace
        for _ in range(2):
            self.assertEqual(self.post({"time": "07:30"}, "request-002")[2]["time"], "07:30")
        self.install.assert_called_once_with("07:30")
        self.install.side_effect = OSError("private failure detail")
        code, _, data = self.post({"time": "09:30", "paused": True}, "request-003")
        self.assertEqual(code, 503)
        self.assertNotIn("private failure detail", str(data))
        self.assertFalse(self.request("/api/studio")[2]["paused"])
