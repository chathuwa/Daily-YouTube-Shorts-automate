"""Credential-free local drafts only. Never use this snapshot for uploads."""

import html
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests


_TOP = "https://top10hq.com/youtube-top-10/"
_COUNTRIES = {
    "US": ("us", "United States"), "GB": ("uk", "United Kingdom"),
    "CA": ("ca", "Canada"), "AU": ("au", "Australia"), "IN": ("in", "India"),
}
_ET = ZoneInfo("America/New_York")
_COLOMBO = timezone(timedelta(hours=5, minutes=30))
_OEMBED = "https://www.youtube.com/oembed"


def _chart(url):
    try:
        response = requests.get(url, timeout=(4, 8), allow_redirects=False)
        text = response.content.decode("utf-8")
        if (response.status_code == 200 and "text/html" in response.headers.get("Content-Type", "")
                and "CF-Mitigated" not in response.headers
                and not re.search("challenge-form|just a moment|verify you are human", text, re.I)):
            return text
    except (requests.RequestException, UnicodeError):
        pass
    return ""


def _normalized(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(text.translate(str.maketrans("–—’“”", "--'\"\"")).split())


def _recent(stamp, now):
    return timedelta(0) <= now - stamp <= timedelta(hours=6)


def _metadata(text, now):
    """Top10HQ provides channel names and posting days, without exact times."""
    result = {}
    for block in text.split('<strong class="a10l-live-when__main">As of ')[1:4]:
        try:
            stamp = datetime.strptime(block.split("<", 1)[0], "%A, %B %d, %Y at %I:%M %p ET")
        except ValueError:
            continue
        if not _recent(stamp.replace(tzinfo=_ET), now):
            continue
        for card in block.split('<div class="a10l-live-nf">')[1:11]:
            link = re.search(r'href="https://www\.youtube\.com/watch\?v=([\w-]{11})" data-yt="\1"', card)
            title = re.search(r"</span>\s*([^<]+)</h3>", card)
            fields = dict(re.findall(r"<dt>(Channel|Posted)</dt><dd>([^<]+)</dd>", card))
            if not link or not title or not fields.get("Channel") or not fields.get("Posted"):
                continue
            try:
                posted = datetime.strptime(f"{fields['Posted']} {stamp.year}", "%B %d %Y")
                if posted > stamp:
                    posted = posted.replace(year=stamp.year - 1)
            except ValueError:
                continue
            posted = posted.replace(tzinfo=_ET)
            if now - posted <= timedelta(hours=72):
                result[link[1]] = {
                    "channel": html.unescape(fields["Channel"]), "title": html.unescape(title[1]),
                    "published_at": posted.isoformat(), "date_precision": "day", "metadata_url": _TOP,
                }
    return result


def _country(region, now):
    slug, name = _COUNTRIES[region]
    url = f"https://kworb.net/youtube/trending/{slug}.html"
    text = _chart(url)
    heading = re.search(rf"Videos trending in {name} \| ([\d-]+ [\d:]+) (EST|EDT)</strong>", text)
    table = re.search(r'<table id="trendingcountry">(.*?)</table>', text, re.S)
    if not heading or not table:
        return []
    try:
        zone = timezone(timedelta(hours=-5 if heading[2] == "EST" else -4))
        stamp = datetime.fromisoformat(heading[1]).replace(tzinfo=zone)
    except ValueError:
        return []
    if not _recent(stamp, now):
        return []
    videos = re.findall(r'href="https://youtu\.be/([a-zA-Z0-9_-]{11})"[^>]*>([^<]+)</a>', table[1])
    return [{"region": region, "index_url": url, "index_at": stamp.isoformat(),
             "video_id": key, "title": html.unescape(title)} for key, title in videos]


def _confirm(item):
    key, expected = item
    url = f"https://www.youtube.com/watch?v={key}"
    try:
        response = requests.get(_OEMBED, params={"url": url, "format": "json"},
                                allow_redirects=False, timeout=(4, 8))
        if response.status_code != 200 or "application/json" not in response.headers.get("Content-Type", ""):
            return None
        data = response.json()
        if (isinstance(data, dict) and data.get("type") == "video" and data.get("provider_name") == "YouTube"
                and all(isinstance(data.get(k), str) and _normalized(data[k]) == _normalized(expected[field])
                        for k, field in (("title", "title"), ("author_name", "channel")))):
            return {**expected, "url": url, "title": data["title"], "channel": data["author_name"]}
    except (requests.RequestException, ValueError):
        pass
    return None


def discover(day: str) -> list[dict]:
    """Intersect recent public rankings and verify each unique video with oEmbed."""
    now = datetime.now(timezone.utc)
    if day != now.astimezone(_COLOMBO).date().isoformat():
        raise ValueError("Preview discovery is only available for today in Colombo")
    meta = _metadata(_chart(_TOP), now)
    if not meta:
        return []
    with ThreadPoolExecutor(max_workers=4) as workers:
        charts = workers.map(lambda region: _country(region, now), _COUNTRIES)
        matches = [row for chart in charts for row in chart if row["video_id"] in meta
                   and _normalized(row["title"]) == _normalized(meta[row["video_id"]]["title"])]
        keys = dict.fromkeys(row["video_id"] for row in matches)
        confirmed = dict(zip(keys, workers.map(_confirm, ((k, meta[k]) for k in keys))))
    return [{**row, **confirmed[row["video_id"]], "observed_on": day, "observed_at": now.isoformat()}
            for row in matches if confirmed[row["video_id"]]]
