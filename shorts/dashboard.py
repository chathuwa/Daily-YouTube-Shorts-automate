"""Loopback-only dashboard for local video files and the existing scheduler."""
import argparse
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from xml.etree import ElementTree

from . import schedule
from .pipeline import COLOMBO, Pipeline, ROOT, today


DAY = re.compile(r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|trial)")
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
STATIC = re.compile(r"/(?:index\.html|(?:(?:assets|design|fonts)/(?:[a-zA-Z0-9_.-]+/)*)?"
                    r"[a-zA-Z0-9_.-]+\.(?:js|mjs|css|svg|png|jpg|jpeg|webp|ico|woff2?|ttf))")
FILES = ("short.mp4", "cover.png", "captions.srt", "upload.json", "story.json",
         "narration.wav", "timing.json", "render.json", "proof.jpg", "selection.json", "trends.json")
MIME = {
    "html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8", "js": "text/javascript",
    "mjs": "text/javascript", "json": "application/json", "svg": "image/svg+xml", "png": "image/png",
    "jpeg": "image/jpeg", "jpg": "image/jpeg", "webp": "image/webp", "ico": "image/x-icon",
    "woff": "font/woff", "woff2": "font/woff2", "ttf": "font/ttf",
    "mp4": "video/mp4", "wav": "audio/wav", "srt": "text/plain; charset=utf-8",
}


def _file(path):
    """Only regular files at their expected paths, never links or junctions."""
    try:
        return path.is_file() and path.resolve(strict=True) == path
    except (OSError, RuntimeError):
        return False


def _data(path, kind=dict):
    if _file(path):
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(value, kind):
                return value
        except (OSError, ValueError, RecursionError):
            pass  # A render may still be writing the file. Try again on the next refresh.
    return None


def _updated(path):
    return datetime.fromtimestamp(path.stat().st_mtime, COLOMBO).isoformat(timespec="seconds")


def _ledger(root):
    db = root/"data"/"history.sqlite3"
    if not _file(db):
        return {"mode": "draft", "paused": False}, []
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=2)) as conn:
        conn.row_factory = sqlite3.Row
        control = conn.execute("SELECT mode,paused FROM control WHERE id=1").fetchone()
        jobs = conn.execute("""SELECT day,state,title,note,topic,source_video_id,video_id,
                               opening_seconds,visibility FROM jobs ORDER BY day='trial',day DESC""")
        return dict(control), [dict(row) for row in jobs if DAY.fullmatch(row["day"])]


def _job(output, row):
    folder = output/row["day"]
    files = [name for name in FILES if _file(folder/name)]
    story = _data(folder/"story.json")
    upload = _data(folder/"upload.json")
    return {**row, "title": row["title"] or (story or {}).get("title") or (upload or {}).get("title"),
            "files": files, "story": story, "render": _data(folder/"render.json"), "upload": upload,
            "bytes": (folder/"short.mp4").stat().st_size if "short.mp4" in files else 0,
            "updatedAt": _updated(folder/files[0]) if files else None}


def _dated_files(folder):
    for path in sorted(folder.glob("????-??-??.json"), reverse=True):
        if DAY.fullmatch(path.stem):
            value = _data(path)
            if value is not None:
                yield path, value


def _activity(root):
    activities = []
    for path, data in _dated_files(root/"data"/"logs"):
        job = data.get("job") if isinstance(data.get("job"), dict) else {}
        state = job.get("state", data.get("state"))
        if not isinstance(state, str) or not re.fullmatch(r"[a-z_]{1,30}", state):
            continue
        activities.append({"day": path.stem, "state": state, "updatedAt": _updated(path),
                           "action": "no work needed" if data.get("action") == "no work needed" else None,
                           "exit_code": data.get("exit_code") if type(data.get("exit_code")) is int else None})
        if len(activities) >= 30:
            break
    return activities


def _windows_task(root):
    """Query the registered trigger without starting the task or reading credentials."""
    try:
        result = subprocess.run(["schtasks.exe", "/Query", "/TN", schedule.NAME, "/XML"],
                                capture_output=True, text=True, timeout=4, check=True,
                                creationflags=schedule.HIDDEN)
        task = ElementTree.fromstring(result.stdout.strip())
        trigger = task.find("{*}Triggers/{*}CalendarTrigger")
        working_dir = task.findtext("{*}Actions/{*}Exec/{*}WorkingDirectory", "")
        if trigger is None or Path(working_dir) != root:
            return False, None
        active = (trigger.findtext("{*}Enabled", "true") == "true"
                  and task.findtext("{*}Settings/{*}Enabled", "true") == "true")
        start = datetime.fromisoformat(trigger.findtext("{*}StartBoundary", ""))
        return active, start.strftime("%H:%M")
    except (OSError, ValueError, subprocess.SubprocessError, ElementTree.ParseError):
        return False, None


def _project(root):
    return sha256(os.fsencode(os.path.normcase(root.resolve()))).hexdigest()


def _existing(port, root):
    """Verify both the app and the project before opening an occupied port."""
    try:
        with closing(HTTPConnection("127.0.0.1", port, timeout=2)) as conn:
            conn.request("HEAD", "/api/instance")
            response = conn.getresponse()
            return response.status == 204 and response.getheader("X-Shortflow-Project") == _project(root)
    except (OSError, HTTPException):
        return False


class Studio(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, root=ROOT, port=8765):
        self.root = Path(root).resolve()
        self.csrf = secrets.token_urlsafe(32)
        self.changes = {}
        self.mutex = threading.Lock()
        self.task_expires = 0
        super().__init__(("127.0.0.1", port), Handler)

    def task(self):
        if self.task_expires <= time.monotonic():
            self.task_state = _windows_task(self.root)
            self.task_expires = time.monotonic()+20
        enabled, at = self.task_state
        config = _data(self.root/"data"/"schedule.json") or {}
        at = at or str(config.get("time"))
        return enabled, at if CLOCK.fullmatch(at) else "18:00"

    def studio(self):
        control, rows = _ledger(self.root)
        output = self.root/"output"
        jobs = [_job(output, row) for row in rows]
        trend_day, ranked, observations = None, [], 0
        for job in jobs:
            folder = output/job["day"]
            selection = _data(folder/"selection.json")
            if selection and isinstance(selection.get("ranked"), list):
                trend_day = job["day"]
                ranked = [row for row in selection["ranked"] if isinstance(row, dict)]
                observations = len(_data(folder/"trends.json", list) or [])
                break
        enabled, at = self.task()
        return {"today": today(), "paused": bool(control["paused"]), "mode": control["mode"],
                "connected": (self.root/".secrets"/"token.json").is_file(),
                "scheduled": enabled, "time": at, "jobs": jobs, "ranked": ranked,
                "trendDay": trend_day, "observations": observations, "activity": _activity(self.root),
                "weekly": next((report for _, report in _dated_files(output/"weekly")), None),
                "csrf": self.csrf}

    def update(self, key, changes):
        if not isinstance(changes, dict) or not changes or changes.keys() - {"time", "paused"}:
            return 400, {"error": "Only schedule time and pause settings can be changed."}
        if "time" in changes and not CLOCK.fullmatch(str(changes["time"])):
            return 400, {"error": "Choose a time between 00:00 and 23:59."}
        if "paused" in changes and type(changes["paused"]) is not bool:
            return 400, {"error": "Choose pause or resume."}
        with self.mutex:
            if key in self.changes:
                if changes != self.changes[key]:
                    return 409, {"error": "This request was already used. Refresh before saving again."}
                return 200, self.studio()
            if "time" in changes and self.task() != (True, changes["time"]):
                try:
                    schedule.install(changes["time"])
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    return 503, {"error": "Could not update Windows Task Scheduler. Check the task and retry."}
                finally:
                    self.task_expires = 0
            if "paused" in changes:
                with closing(Pipeline(self.root)) as pipeline:
                    if bool(pipeline.settings["paused"]) != changes["paused"]:
                        pipeline.pause(changes["paused"])
            if len(self.changes) >= 256:
                del self.changes[next(iter(self.changes))]
            self.changes[key] = changes
            return 200, self.studio()


def _range(header, size):
    """Inclusive offsets for one HTTP byte range, including suffix ranges."""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header)
    if not match or not any(match.groups()):
        raise ValueError
    first, last = match.groups()
    start = int(first) if first else max(0, size-int(last))
    end = min(size-1, int(last)) if first and last else size-1
    if start > end:
        raise ValueError
    return start, end


class Handler(BaseHTTPRequestHandler):
    server_version = "ShortsStudio"
    timeout = 15

    def log_message(self, *_):
        # The Windows launcher may use pythonw without a console.
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' blob: data:; media-src 'self' blob:; form-action 'self'")
        super().end_headers()

    def _json(self, status, value):
        body = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file_response(self, path, download):
        if not _file(path):
            return self._json(404, {"error": "File unavailable. Refresh the studio."})
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            part = self.headers.get("Range")
            start, end = 0, size-1
            if part:
                try:
                    start, end = _range(part, size)
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                stream.seek(start)
            self.send_response(206 if part else 200)
            if part:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
            remaining = end-start+1
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(remaining))
            self.send_header("Content-Type", MIME[path.suffix[1:]])
            self.end_headers()
            if self.command != "HEAD":
                while remaining and (chunk := stream.read(min(remaining, 256*1024))):
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def _settings(self, host):
        if (self.headers.get("Origin") != "http://"+host
                or self.headers.get("X-CSRF-Token") != self.server.csrf):
            return self._json(403, {"error": "Refresh this page to reconnect before saving."})
        key = self.headers.get("Idempotency-Key", "")
        size = self.headers.get("Content-Length", "")
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers
                or not re.fullmatch(r"[a-zA-Z0-9._:-]{8,128}", key)
                or not re.fullmatch(r"[0-9]{1,4}", size) or not 0 < int(size) <= 1024):
            return self._json(400, {"error": "Invalid request. Refresh the page and try again."})
        try:
            changes = json.loads(self.rfile.read(int(size)))
        except (ValueError, RecursionError):
            return self._json(400, {"error": "Check the schedule settings and try again."})
        return self._json(*self.server.update(key, changes))

    def _dispatch(self):
        host = self.headers.get("Host")
        if host not in {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}:
            return self._json(403, {"error": "Open the studio on this computer."})
        route, _, query = self.path.partition("?")
        if self.command == "POST":
            if route == "/api/settings":
                return self._settings(host)
        elif self.command == "HEAD" and route == "/api/instance":
            self.send_response(204)
            self.send_header("X-Shortflow-Project", _project(self.server.root))
            return self.end_headers()
        elif route == "/api/studio":
            return self._json(200, self.server.studio())
        elif route.startswith("/files/"):
            parts = route.split("/")
            if len(parts) == 4 and DAY.fullmatch(parts[2]) and parts[3] in FILES:
                return self._file_response(self.server.root/"output"/parts[2]/parts[3], query == "download=1")
        else:
            route = "/index.html" if route == "/" else route
            if STATIC.fullmatch(route) and ".." not in route and "//" not in route:
                return self._file_response(self.server.root/"web"/route[1:], False)
        self._json(404, {"error": "Page unavailable."})

    def do_GET(self):
        try:
            self._dispatch()
        except (ConnectionError, TimeoutError):
            pass  # A player can abandon an earlier range request when scrubbing.
        except (OSError, ValueError, sqlite3.Error):
            self._json(503, {"error": "The studio cannot read local data right now. Refresh and try again."})

    do_HEAD = do_GET
    do_POST = do_GET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Open the studio in the default browser")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        server = Studio(root=ROOT, port=args.port)
    except OSError:
        if args.open and _existing(args.port, ROOT):
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
            return
        error = f"Shortflow could not use port {args.port}. Start with --port to choose another."
        if args.open and sys.stderr is None and os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, error, "Shortflow", 0x10)
        raise SystemExit(error) from None
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        if sys.stdout is not None:
            print(url, flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
