"""Persistent daily jobs. All outbound writes start with a committed SQLite claim."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import editorial, evidence, media, weekly, youtube


ROOT = Path(__file__).resolve().parents[1]
REGIONS = ["US", "GB", "IN", "AU", "BR", "ZA", "PH", "CA"]
COLOMBO = timezone(timedelta(hours=5, minutes=30))
TRIAL = "trial"
CHECKS = ("muted", "sound", "captions", "facts", "title")
EDITABLE = ("draft", "rendered", "approved")


def today():
    return datetime.now(COLOMBO).date().isoformat()


class Pipeline:
    def __init__(self, root=ROOT):
        self.root = root
        (root / "data").mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(root/"data"/"history.sqlite3", timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS control(
                id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL DEFAULT 0,
                channel TEXT, audience INTEGER, mode TEXT NOT NULL DEFAULT 'draft',
                confirmed TEXT
            );
            INSERT OR IGNORE INTO control(id) VALUES (1);
            CREATE TABLE IF NOT EXISTS jobs(
                day TEXT PRIMARY KEY, state TEXT NOT NULL, note TEXT, snapshot TEXT, digest TEXT,
                topic TEXT UNIQUE, source_video_id TEXT UNIQUE, title TEXT, opening_seconds REAL,
                channel TEXT, audience INTEGER, visibility TEXT, video_id TEXT UNIQUE
            );
            INSERT OR IGNORE INTO jobs(day,state) VALUES('trial','draft');
        """)

    def close(self):
        self.db.close()

    def folder(self, day):
        return self.root/"output"/day

    @property
    def settings(self):
        return dict(self.db.execute("SELECT * FROM control").fetchone())

    def job(self, day):
        row = self.db.execute("SELECT * FROM jobs WHERE day=?", (day,)).fetchone()
        if row is None:
            raise ValueError("No job found. Run start first.")
        return {k: row[k] for k in row.keys() if k != "snapshot" and row[k] is not None}

    def status(self):
        return {"day": today(), "settings": self.settings,
                "oauth_client": youtube.CLIENT.is_file(), "oauth_token": youtube.TOKEN.is_file(),
                "data_api_configured": youtube.TOKEN.is_file() or bool(os.getenv("YOUTUBE_API_KEY", "").strip()),
                "jobs": [self.job(r[0]) for r in self.db.execute(
                    "SELECT day FROM jobs ORDER BY day DESC LIMIT 8")]}

    def pause(self, value):
        with self.db:
            self.db.execute("UPDATE control SET paused=?", (int(value),))
        return self.settings

    def select(self, channel, kids):
        if type(kids) != bool or [r["id"] for r in youtube.channels()] != [channel]:
            raise ValueError("Choose the single authorized channel and set its audience explicitly.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            cfg = self.settings
            if (cfg["channel"], cfg["audience"]) == (channel, kids):
                return cfg
            trial = self.job(TRIAL)
            if trial["state"] in ("processing", "uploading", "unknown"):
                raise ValueError("Resolve the outstanding private upload before switching channels.")
            if trial["state"] == "private":
                key = f'trial-{cfg["channel"]}-{cfg["audience"]}'
                self.db.execute("UPDATE jobs SET day=? WHERE day='trial'", (key,))
            prior = f"trial-{channel}-{int(kids)}"
            if self.db.execute("SELECT 1 FROM jobs WHERE day=?", (prior,)).fetchone():
                self.db.execute("DELETE FROM jobs WHERE day='trial' AND video_id IS NULL")
                self.db.execute("UPDATE jobs SET day='trial' WHERE day=?", (prior,))
            self.db.execute("INSERT OR IGNORE INTO jobs(day,state) VALUES('trial','draft')")
            self.db.execute("UPDATE control SET channel=?, audience=?, confirmed=NULL, mode='draft'",
                            (channel, kids))
        return self.settings

    def confirm(self, video_id, studio_checked):
        job = self.job(TRIAL)
        cfg = self.settings
        if (studio_checked is not True or job["state"] != "private" or job["video_id"] != video_id
                or (job["channel"], job["audience"]) != (cfg["channel"], cfg["audience"])):
            raise ValueError("Check this private test and its channel in Studio first.")
        if not self._verify_private(job):
            raise ValueError("YouTube is still processing the test.")
        with self.db:
            self.db.execute("UPDATE control SET confirmed=? WHERE channel=? AND audience=?",
                            (video_id, job["channel"], job["audience"]))
        return self.settings

    def mode(self, mode):
        if mode not in ("draft", "private", "public"):
            raise ValueError("Unknown publishing mode.")
        with self.db:
            result = self.db.execute("""UPDATE control SET mode=? WHERE ?='draft'
                                       OR confirmed IS NOT NULL""", (mode, mode))
            if not result.rowcount:
                raise ValueError("Confirm a successful private test in Studio before enabling uploads.")
        return self.settings

    def covered(self, except_day=""):
        return [dict(row) for row in self.db.execute(
            "SELECT topic, source_video_id, title FROM jobs WHERE topic IS NOT NULL AND day!=?",
            (except_day,))]

    def start(self):
        day = today()
        if self.settings["paused"]:
            return {"state": "paused"}
        current = self.db.execute("SELECT * FROM jobs WHERE day=?", (day,)).fetchone()
        if current and current["state"] != "draft":
            return self.job(day)
        if current:
            rows = json.loads(current["snapshot"])
        else:
            if datetime.fromisoformat(day).weekday() == 0:
                self.report()
            preview = not self.status()["data_api_configured"]
            if preview:
                from .preview import discover
                rows = discover(day)
            else:
                rows = youtube.collect_trends(REGIONS, day)
        previous = self.covered()
        fresh = editorial.rank(rows, day, {r["source_video_id"] for r in previous})
        if not current:
            with self.db:
                result = self.db.execute(
                    "INSERT OR IGNORE INTO jobs(day,state,snapshot,visibility) VALUES(?,?,?,?)",
                    (day, "draft" if fresh else "skipped", json.dumps(rows),
                     "preview" if preview else None))
                if not result.rowcount:
                    return self.job(day)
        folder = self.folder(day)
        folder.mkdir(parents=True, exist_ok=True)
        media.save(folder/"trends.json", rows)
        media.save(folder/"selection.json", {"day": day, "ranked": fresh, "previous": previous})
        return self.job(day)

    def hold(self, day, reason):
        if not reason.strip():
            raise ValueError("Explain the reason for review.")
        with self.db:
            self.db.execute("""UPDATE jobs SET state='held',note=? WHERE day=?
                               AND state IN ('draft','rendered','approved','processing')""", (reason[:500], day))
        return self.job(day)

    def story(self, day):
        self._active(day)
        story = media.read(self.folder(day)/"story.json")
        previous = self.covered(day)
        snapshot = self.db.execute("SELECT snapshot FROM jobs WHERE day=?", (day,)).fetchone()
        if not snapshot:
            raise ValueError("Collect the trend snapshot first.")
        trial = day == TRIAL
        if trial:
            if story.get("source_video_id"):
                raise ValueError("The trial cannot be a live trend.")
            candidates = []
        else:
            excluded = {p["source_video_id"] for p in previous}
            candidates = [row for row in json.loads(snapshot[0]) if row["video_id"] not in excluded]
        editorial.validate_story(story, candidates, story["day"] if trial else day,
                                 {p["topic"] for p in previous}, demo=trial)
        if not trial and story["title"].casefold() in {p["title"].casefold() for p in previous}:
            raise ValueError("That opening has been used before.")
        evidence.check_sources(story["sources"])
        return story

    def prepare(self, day):
        self._require_editable(day)
        story = self.story(day)
        plan = media.narration_plan(story)
        media.save(self.folder(day)/"narration-plan.json", plan)
        return plan

    def _require_editable(self, day):
        if self.job(day)["state"] not in EDITABLE:
            raise ValueError("This job is locked. Check status before proceeding.")

    def render(self, day, *, manual=None):
        self._active(day)
        self._require_editable(day)
        folder = self.folder(day)
        self._transition(day, EDITABLE, "rendering", digest=None, topic=None, source_video_id=None)
        try:
            story = self.story(day)
            media.timing(folder, story, starts=manual)
            result = media.render(folder, story)
        except Exception:
            self._transition(day, ["rendering"], "draft")
            raise
        self._transition(day, ["rendering"], "rendered", digest=result["digest"],
                         opening_seconds=result["opening_seconds"])
        return result

    def _transition(self, day, before, after, *, expected=None, **fields):
        # Fields and states originate in this module, never in external JSON.
        updates = ", ".join(["state=?"]+[f"{key}=?" for key in fields])
        choices = ",".join("?" for _ in before)
        match = " AND digest=?" if expected else ""
        with self.db:
            result = self.db.execute(
                f"UPDATE jobs SET {updates} WHERE day=? AND state IN ({choices}){match}",
                (after, *fields.values(), day, *before, *((expected,) if expected else ())))
            if not result.rowcount:
                raise ValueError("Job state changed or is locked. No new operation started.")

    def _active(self, day):
        if day != TRIAL and day != today():
            raise ValueError("The story has expired.")
        if self.settings["paused"]:
            raise ValueError("Automation is paused.")

    def _packet(self, day):
        folder = self.folder(day)
        story = self.story(day)
        if media.digest(folder, media.OUTPUTS) != self.job(day).get("digest"):
            raise ValueError("The reviewed files changed. Render and review the new version.")
        if media.metadata(story) != media.read(folder/"upload.json"):
            raise ValueError("Title or source links do not match the story.")
        return story

    def review(self, day, digest, checks):
        job = self.job(day)
        if (job.get("digest") != digest or not digest
                or not all(checks.get(k) is True for k in CHECKS)):
            raise ValueError("A check is missing or the reviewed export is stale.")
        story = self._packet(day)
        self._transition(day, ["rendered"], "approved", expected=digest,
                         topic=None if day == TRIAL else story["topic"],
                         source_video_id=story.get("source_video_id"), title=story["title"])
        return self.job(day)

    def _ready(self, day, cfg):
        self._active(day)
        if cfg != self.settings:
            raise ValueError("Publishing settings changed. Check the channel and pause control.")
        if not cfg["channel"] or cfg["audience"] not in (0, 1):
            raise ValueError("Select the channel and audience first.")
        if day != TRIAL and (not cfg["confirmed"] or cfg["mode"] not in ("private", "public")):
            raise ValueError("Live publishing has not been enabled.")

    def deliver(self, day):
        """Never automatically repeat an ambiguous insert, even after a crash."""
        job = self.job(day)
        if job["state"] == "processing":
            return self.finish(day)
        if job["state"] != "approved":
            return job
        cfg = self.settings
        if job.get("visibility") == "preview" or (day != TRIAL and cfg["mode"] == "draft"):
            return job
        self._ready(day, cfg)
        story = self._packet(day)
        if [c["id"] for c in youtube.channels()] != [cfg["channel"]]:
            raise ValueError("OAuth identity changed.")
        self._ready(day, cfg)
        visibility = "private" if day == TRIAL else cfg["mode"]
        self._transition(day, ["approved"], "uploading", expected=job["digest"],
                         channel=cfg["channel"], audience=cfg["audience"], visibility=visibility)
        try:
            self._ready(day, cfg)
            if media.digest(self.folder(day), media.OUTPUTS) != job["digest"]:
                raise ValueError("Reviewed files changed before upload.")
            video_id = youtube.upload_private(self.folder(day)/"short.mp4", media.metadata(story),
                                              cfg["channel"], bool(cfg["audience"]))
        except Exception:
            self._transition(day, ["uploading"], "unknown", note="Check Studio before any other action.")
            raise
        self._transition(day, ["uploading"], "processing", video_id=video_id)
        return self.finish(day)

    def _verify_private(self, job):
        status = youtube.video_status(job["video_id"])
        if (status["channel_id"] != job["channel"] or status["privacy"] != "private"
                or status["made_for_kids"] is not bool(job["audience"])):
            raise ValueError("Private video channel, visibility or audience mismatch.")
        if status["processing"] != "succeeded":
            if status["processing"] == "processing":
                return False
            raise ValueError("YouTube did not confirm successful processing.")
        return True

    def finish(self, day):
        job = self.job(day)
        if job["state"] != "processing":
            return job
        cfg = self.settings
        self._ready(day, cfg)
        if (cfg["channel"], cfg["audience"]) != (job["channel"], job["audience"]):
            raise ValueError("Channel or audience changed during upload.")
        try:
            if not self._verify_private(job):
                return job
        except ValueError:
            self.hold(day, "Check the uploaded video in Studio. Private verification failed.")
            raise
        if day == TRIAL or job["visibility"] == "private" or cfg["mode"] != "public":
            self._transition(day, ["processing"], "private")
        else:
            self._ready(day, cfg)
            self._packet(day)
            self._transition(day, ["processing"], "publishing")
            try:
                self._ready(day, cfg)
                youtube.make_public(job["video_id"], cfg["channel"], bool(cfg["audience"]))
            except Exception:
                self._transition(day, ["publishing"], "unknown", note="Check visibility in Studio.")
                raise
            self._transition(day, ["publishing"], "published")
        return self.job(day)

    def report(self):
        self._active(today())
        rows = [dict(row) for row in self.db.execute(
            "SELECT * FROM jobs WHERE state='published' AND channel=?", (self.settings["channel"],))]
        report = weekly.build_report(rows, today())
        folder = self.root/"output"/"weekly"
        folder.mkdir(parents=True, exist_ok=True)
        media.save(folder/f"{today()}.json", report)
        return report
