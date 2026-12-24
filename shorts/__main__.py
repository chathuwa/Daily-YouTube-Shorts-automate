"""Run with python -m shorts --help in the project environment."""
import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from . import media, youtube
from .pipeline import Pipeline, CHECKS, TRIAL, today


def parser():
    root = argparse.ArgumentParser(description="Local YouTube Shorts production")
    commands = root.add_subparsers(dest="cmd", required=True)
    for name in ("status", "start", "pause", "resume", "connect", "channels", "weekly"):
        commands.add_parser(name)
    select = commands.add_parser("select")
    select.add_argument("--channel", required=True)
    select.add_argument("--audience", required=True, choices=["kids", "general"])
    commands.add_parser("mode").add_argument("mode", choices=["draft", "private", "public"])
    confirm = commands.add_parser("confirm")
    confirm.add_argument("--video-id", required=True)
    confirm.add_argument("--studio-checked", action="store_true", required=True)
    commands.add_parser("hold").add_argument("reason")
    for name in ("prepare", "render", "review", "deliver", "private-test"):
        action = commands.add_parser(name)
        if name in ("prepare", "render", "review"):
            action.add_argument("--trial", action="store_true", help="Use the isolated trial folder")
        if name == "render":
            action.add_argument("--starts", type=Path, help="Manually checked JSON array of word starts")
        if name == "review":
            action.add_argument("--digest", required=True)
            for flag in CHECKS:
                action.add_argument("--"+flag, action="store_true", required=True)
        if name in ("deliver", "private-test"):
            action.add_argument("--wait", type=int, default=120, help="Seconds to wait for processing")
    return root


def run(app, args):
    cmd = args.cmd
    day = TRIAL if getattr(args, "trial", False) or cmd == "private-test" else today()
    if cmd == "status":
        return app.status()
    if cmd == "start":
        return app.start()
    if cmd == "prepare":
        return app.prepare(day)
    if cmd == "render":
        return app.render(day, manual=media.read(args.starts) if args.starts else None)
    if cmd == "review":
        return app.review(day, args.digest, vars(args))
    if cmd == "hold":
        return app.hold(day, args.reason)
    if cmd in ("pause", "resume"):
        return app.pause(cmd == "pause")
    if cmd == "select":
        return app.select(args.channel, args.audience == "kids")
    if cmd == "connect":
        return youtube.oauth_connect()
    if cmd == "channels":
        return youtube.channels()
    if cmd == "mode":
        return app.mode(args.mode)
    if cmd == "confirm":
        return app.confirm(args.video_id, args.studio_checked)
    if cmd == "weekly":
        return app.report()
    if cmd in ("deliver", "private-test"):
        job = app.deliver(day)
        deadline = time.monotonic()+args.wait
        while job["state"] == "processing" and time.monotonic() < deadline:
            time.sleep(min(10, max(0, deadline-time.monotonic())))
            job = app.finish(day)
        if job.get("video_id"):
            job["studio"] = f'https://studio.youtube.com/video/{job["video_id"]}/edit'
        return job
    raise ValueError("Unknown command")


def main():
    args = parser().parse_args()
    with closing(Pipeline()) as app:
        try:
            print(json.dumps(run(app, args), indent=2))
        except (ValueError, RuntimeError, OSError, KeyError, TypeError, sqlite3.Error) as error:
            print(json.dumps({"error": str(error), "command": args.cmd}), file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
