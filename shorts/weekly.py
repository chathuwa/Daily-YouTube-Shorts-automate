"""Compare published Shorts in two complete, non-overlapping calendar windows."""

from datetime import date, timedelta
from math import isfinite
from statistics import median

from . import youtube


_METRICS = {
    "window": "Each week covers Shorts published in that week and their activity in that window. "
              "Later uploads have fewer days to accumulate views. Recent data may be incomplete.",
    "views": "Reported views summed across the week's Shorts.",
    "shares": "Reported shares summed across the week's Shorts.",
    "shares_per_1000": "Total shares divided by total views, multiplied by 1,000.",
    "title": "The spoken opening question. Videos are ranked by opening retention.",
    "opening_seconds": "Duration of that question in seconds.",
    "opening_retention": "Audience watch ratio at 10% of the video, expressed as a percentage. "
                         "This estimates early attention. The question may end at another time.",
    "average_view_percentage": "Average percentage of the video watched, as reported by YouTube.",
    "summary": "Question duration and both retention measures are medians of available per-video "
               "values. Coverage counts the videos contributing to each measure. Totals require "
               "all videos to report. A null means unavailable or undefined.",
    "change": "Recent week minus previous week. Retention changes are in percentage points.",
}


def _number(value):
    if type(value) in (int, float) and isfinite(value) and value >= 0:
        return value
    return None


def _rate(shares, views):
    return round(1000 * shares / views, 2) if views and shares is not None else None


def _video(row, start, end):
    result = {"day": row["day"], "video_id": row["video_id"], "title": row.get("title"),
              "opening_seconds": _number(row.get("opening_seconds")) or None}
    try:
        stats = youtube.analytics(row["video_id"], start, end) or {}
    except (youtube.YouTubeError, ValueError, TypeError, KeyError):
        result["error"] = "Analytics unavailable. Check API access and reporting dates."
        stats = {}
    for name in ("views", "shares", "opening_retention", "average_view_percentage"):
        result[name] = _number(stats.get(name))
    result["shares_per_1000"] = _rate(result["shares"], result["views"])
    if result["views"] == 0:
        result["opening_retention"] = result["average_view_percentage"] = None
    return result


def _week(records, first):
    start, end = first.isoformat(), (first + timedelta(days=6)).isoformat()
    videos = [_video(row, start, end) for row in records if start <= row["day"] <= end]
    videos.sort(key=lambda v: (v["opening_retention"] is None, -(v["opening_retention"] or 0)))
    summary = {"published": len(videos)}
    coverage = {}
    for metric in ("views", "shares", "opening_seconds", "opening_retention", "average_view_percentage"):
        values = [v[metric] for v in videos if v[metric] is not None]
        coverage[metric] = len(values)
        if metric in ("views", "shares"):
            summary[metric] = sum(values) if values and len(values) == len(videos) else None
        else:
            summary[metric] = round(median(values), 2) if values else None
    summary["shares_per_1000"] = _rate(summary["shares"], summary["views"])
    return {"start": start, "end": end, "videos": videos, "summary": summary, "coverage": coverage}


def _experiment(videos):
    # A small observational sample suggests a test, never a causal conclusion.
    short, long = [], []
    for video in videos:
        seconds, retention = video["opening_seconds"], video["opening_retention"]
        if seconds and retention is not None:
            (short if seconds <= 3 else long).append(retention)
    if min(len(short), len(long)) >= 2:
        reason = (f"Over two weeks, median opening retention was {median(short):.1f}% "
                  f"for {len(short)} questions up to three seconds and {median(long):.1f}% "
                  f"for {len(long)} longer questions. Topics and audience sizes varied.")
        target = "four" if median(long) > median(short) else "two"
        control = "three"
    else:
        reason = ("Too few measured openings on both sides of three seconds to identify a pattern. "
                  "Collect a baseline before drawing conclusions.")
        target, control = "two", "four"
    test = (f"Next week, test questions lasting {target} seconds against {control} seconds. "
            "Alternate lengths on successive Shorts by varying the wording. Keep delivery pace "
            "and visual style steady. Compare median opening retention for the two groups.")
    return reason, test


def build_report(published: list[dict], day: str) -> dict:
    """Query only each publication cohort's own week and leave missing observations visible."""
    today = date.fromisoformat(day)
    records = {row["video_id"]: row for row in published if row.get("video_id") and row.get("day")}
    week = _week(records.values(), today - timedelta(days=7))
    previous = _week(records.values(), today - timedelta(days=14))
    change = {}
    for key, value in week["summary"].items():
        prior = previous["summary"][key]
        change[key] = round(value - prior, 2) if value is not None and prior is not None else None
    reason, test = _experiment(week["videos"] + previous["videos"])
    return {"day": day, "metrics": dict(_METRICS), "week": week, "previous_week": previous,
            "change": change, "rationale": reason, "next_test": test}
