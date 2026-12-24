"""Deterministic gates for trend snapshots and independently reviewed stories.

These checks enforce the evidence format. Only a reviewer reading the sources
can establish factual support, editorial independence and relevance.
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import parse_qs, urlsplit


_COLOMBO = timezone(timedelta(hours=5, minutes=30))
_FRESH = timedelta(hours=72)
_VIDEO_ID = re.compile(r"[a-zA-Z0-9_-]{11}")
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _start(day: str) -> datetime:
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("Expected day in YYYY-MM-DD format")
    return datetime.combine(date.fromisoformat(day), time.min, _COLOMBO)


def _instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include its UTC offset")
    return parsed.astimezone(timezone.utc)


def rank(candidates: list[dict], day: str, excluded_video_ids: set[str]) -> list[dict]:
    """Prioritize international reach, then publication time, without counting a region twice."""
    start = _start(day)
    end = start + timedelta(days=1)
    now = datetime.now(timezone.utc)
    today = start <= now < end
    grouped = {}
    for row in candidates:
        if not isinstance(row, dict) or row.get("observed_on") != day:
            continue
        fields = ("video_id", "title", "channel", "region", "published_at")
        if any(not isinstance(row.get(k), str) or not row[k].strip() for k in fields):
            continue
        key = row["video_id"]
        if not _VIDEO_ID.fullmatch(key) or key in excluded_video_ids:
            continue
        if row.get("url") != f"https://www.youtube.com/watch?v={key}":
            continue
        if not re.fullmatch(r"[A-Z]{2}", row["region"]):
            continue
        try:
            published = _instant(row["published_at"])
            # Historical snapshots without precise capture times only establish
            # the day. Use the first possible instant for their age cutoff.
            captured = _instant(row["observed_at"]) if "observed_at" in row else None
        except (TypeError, ValueError, OverflowError):
            continue
        if captured and (not start <= captured < end or published > captured):
            continue
        if published >= end or (today and (published > now or (captured and captured > now))):
            continue
        reference = now if today else (captured or start)
        if reference - published > _FRESH:
            continue
        result = grouped.setdefault(key, {**row, "regions": set()})
        result["regions"].add(row["region"])

    def priority(row):
        return (-len(row["regions"]), -_instant(row["published_at"]).timestamp(), row["video_id"])

    return [{**row, "regions": sorted(row["regions"])}
            for row in sorted(grouped.values(), key=priority)]


def _text(value, field: str, limit: int) -> str:
    if (not isinstance(value, str) or not value.strip() or value != value.strip()
            or not value.isprintable() or len(value) > limit or "<" in value or ">" in value):
        raise ValueError(f"{field} must be clean single-line text of 1–{limit} characters")
    return value


def _domain(url: str) -> str:
    """Screen URL syntax and group related hosts. This is not a DNS or ownership check."""
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.netloc.lower() != host or "\\" in url
            or any(c.isspace() for c in url) or len(host) > 253 or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)):
        raise ValueError("Source must be an HTTPS URL on a named host without credentials or port")
    parts = host.split(".")
    if parts[-1] in {"localhost", "internal", "local", "lan", "home"}:
        raise ValueError("Source must be a public web page")
    # Collapse subdomains, including common country-specific domain structures.
    count = 3 if len(parts[-1]) == 2 and parts[-2] in {
        "ac", "co", "com", "edu", "gov", "go", "net", "org", "or",
    } else 2
    return ".".join(parts[-count:])


def _is_trend_link(url: str, domain: str, video_id: str | None) -> bool:
    """Also reject short links and alternate YouTube players for the seed video."""
    if not video_id or domain not in {"youtube.com", "youtube-nocookie.com", "youtu.be"}:
        return False
    parsed = urlsplit(url)
    return video_id in parsed.path.split("/") or video_id in parse_qs(parsed.query).get("v", [])


def validate_story(story: dict, candidates: list[dict], day: str, previous_topics: set[str],
                   *, demo: bool = False) -> None:
    """Reject incomplete or unsafe drafts before narration and again before upload."""
    _start(day)
    if not isinstance(story, dict) or story.get("day") != day:
        raise ValueError("Story must be for the run day")
    topic = _text(story.get("topic"), "topic", 100)
    if not _SLUG.fullmatch(topic):
        raise ValueError("topic must be a lowercase hyphenated slug")
    if topic in previous_topics:
        raise ValueError("Previously covered topic")
    video_id = story.get("source_video_id")
    if video_id is not None and (not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id)):
        raise ValueError("source_video_id must be a valid YouTube ID")
    if not demo and video_id not in [row["video_id"] for row in rank(candidates, day, set())]:
        raise ValueError("source_video_id must identify a fresh trend from today's snapshot")
    _text(story.get("why_today"), "why_today", 1000)
    _text(story.get("global_relevance"), "global_relevance", 1000)
    title = _text(story.get("title"), "title", 100)
    if not title.endswith("?"):
        raise ValueError("The title must be the opening question")

    review = story.get("review")
    if not isinstance(review, dict) or review.get("checked_on") != day:
        raise ValueError("Missing or stale review")
    for field in ("verified", "english", "original", "answers_question"):
        if review.get(field) is not True:
            raise ValueError(f"Reviewer has not confirmed {field}")
    if review.get("uncertainties") != []:
        raise ValueError("Review must explicitly report no remaining uncertainties")
    _text(review.get("notes"), "review.notes", 4000)

    sources = story.get("sources")
    if not isinstance(sources, list) or len(sources) < 2:
        raise ValueError("Provide at least two editorial sources")
    domains, publishers = [], []
    seen_urls = set()
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("Expected a source object")
        url = _text(source.get("url"), "source.url", 2048)
        domain = _domain(url)
        if url in seen_urls or _is_trend_link(url, domain, video_id):
            raise ValueError("Sources must be distinct from each other and the source video")
        seen_urls.add(url)
        _text(source.get("title"), "source.title", 500)
        domains.append(domain)
        publishers.append(_text(source.get("publisher"), "source.publisher", 200).casefold())

    scenes = story.get("scenes")
    if not isinstance(scenes, list) or not 4 <= len(scenes) <= 6:
        raise ValueError("Expected 4–6 scenes")
    cited = set()
    words = 0
    for i, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ValueError("Expected a scene object")
        text = _text(scene.get("text"), "scene.text", 800)
        if i == 0 and text != title:
            raise ValueError("The opening must match the title exactly")
        if i == len(scenes) - 1 and not text.endswith((".", "!")):
            raise ValueError("End with a complete answer")
        words += len(text.split())
        _text(scene.get("label"), "scene.label", 30)
        keywords = scene.get("keywords")
        if not isinstance(keywords, list) or not 1 <= len(keywords) <= 3:
            raise ValueError("Each scene needs 1–3 keywords")
        for keyword in keywords:
            _text(keyword, "scene keyword", 16)
        refs = scene.get("source_ids")
        if (not isinstance(refs, list) or (i and not refs)
                or any(type(ref) is not int or not 1 <= ref <= len(sources) for ref in refs)):
            raise ValueError(f"Scene {i + 1} needs valid 1-based source_ids")
        if i:
            cited.update(ref - 1 for ref in refs)
    if len({domains[i] for i in cited}) < 2 or len({publishers[i] for i in cited}) < 2:
        raise ValueError("Cite at least two independent domains and publishers in the explanation")
    if not 45 <= words <= 85:
        raise ValueError(f"Expected 45–85 spoken words, found {words}")
