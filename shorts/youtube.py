"""YouTube REST adapters. Only oauth_connect opens a browser.

An ambiguous upload must be reconciled in Studio. No request automatically
replays a write, follows a redirect, or logs a credential or upload URL.
"""

import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


SECRETS = Path(__file__).resolve().parents[1] / ".secrets"
TOKEN = SECRETS / "token.json"
CLIENT = SECRETS / "client_secret.json"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
DATA = "https://youtube.googleapis.com/youtube/v3"
UPLOAD = "https://youtube.googleapis.com/upload/youtube/v3/videos"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports"


class YouTubeError(RuntimeError):
    """A safe error for the run log."""


def _save_token(credentials: Credentials):
    temp = NamedTemporaryFile(mode="w", dir=TOKEN.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write(credentials.to_json())
        path.replace(TOKEN)
    finally:
        path.unlink(missing_ok=True)


def _auth() -> dict:
    if not TOKEN.is_file():
        raise YouTubeError("Connect YouTube with Google OAuth first.")
    try:
        credentials = Credentials.from_authorized_user_file(str(TOKEN))
        if not credentials.valid:
            credentials.refresh(Request())
            _save_token(credentials)
        return {"Authorization": f"Bearer {credentials.token}"}
    except Exception:
        # OAuth exceptions can include sensitive details.
        raise YouTubeError("Could not load or refresh Google credentials. Reconnect YouTube.") from None


def _request(method, url, *, headers, timeout=30, **kwargs):
    try:
        response = requests.request(
            method, url, headers=headers, timeout=(10, timeout), allow_redirects=False, **kwargs
        )
    except requests.RequestException:
        raise YouTubeError("YouTube request interrupted. Check Studio before retrying any write.") from None
    if not 200 <= response.status_code < 300:
        raise YouTubeError(f"YouTube returned HTTP {response.status_code}. Check API access and quota.")
    return response


def _body(response):
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or "error" in body:
        raise YouTubeError("Missing or invalid YouTube response.")
    return body


def _video_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", value):
        raise YouTubeError("Invalid or missing YouTube video ID.")
    return value


def collect_trends(regions: list[str], observed_on: str, limit: int = 25) -> list[dict]:
    """Return a separate observation for every region where a video charts."""
    date.fromisoformat(observed_on)
    regions = list(dict.fromkeys(r.strip().upper() for r in regions))
    if not regions or not all(re.fullmatch("[A-Z]{2}", r) for r in regions):
        raise ValueError("Supply two-letter YouTube regions.")
    if not 1 <= limit <= 50:
        raise ValueError("The per-region limit must be between 1 and 50.")
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key and not TOKEN.is_file():
        raise YouTubeError("Set YOUTUBE_API_KEY or connect YouTube before collecting trends.")
    headers = {"X-Goog-Api-Key": key} if key else _auth()
    observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = []
    for region in regions:
        params = {
            "part": "snippet",
            "chart": "mostPopular",
            "regionCode": region,
            "maxResults": limit,
            "fields": "items(id,snippet(title,publishedAt,channelTitle))",
        }
        page = _body(_request("GET", f"{DATA}/videos", headers=headers, params=params))
        for item in page.get("items", []):
            video_id = _video_id(item.get("id"))
            snippet = item["snippet"]
            results.append({
                "video_id": video_id,
                "title": snippet["title"],
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "region": region,
                "observed_on": observed_on,
                "observed_at": observed_at,
                "published_at": snippet["publishedAt"],
                "channel": snippet["channelTitle"],
            })
    return results


def _channels(headers: dict) -> list[dict]:
    params = {"part": "snippet", "mine": "true", "maxResults": 50}
    page = _body(_request("GET", f"{DATA}/channels", headers=headers, params=params))
    if page.get("nextPageToken"):
        raise YouTubeError("Ambiguous channel selection. Reconnect with a single channel.")
    return [{"id": i["id"], "title": i["snippet"]["title"]} for i in page.get("items", [])]


def channels() -> list[dict]:
    return _channels(_auth())


def oauth_connect() -> list[dict]:
    if not CLIENT.is_file():
        raise YouTubeError("Save the Desktop OAuth client as .secrets/client_secret.json.")
    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(CLIENT), scopes=SCOPES, autogenerate_code_verifier=True
        )
        credentials = flow.run_local_server(
            host="127.0.0.1", port=0, timeout_seconds=300, prompt="select_account consent",
            access_type="offline", authorization_prompt_message=None,
        )
    except Exception:
        raise YouTubeError("Google OAuth did not complete. Check Desktop client and access.") from None
    granted = credentials.granted_scopes
    if granted is None:
        granted = credentials.scopes or []
    if not credentials.refresh_token or not set(SCOPES).issubset(granted):
        raise YouTubeError("Reconnect and grant all requested YouTube permissions for offline use.")
    accounts = _channels({"Authorization": f"Bearer {credentials.token}"})
    if len(accounts) != 1:
        raise YouTubeError("Choose exactly one YouTube channel during Google sign-in.")
    _save_token(credentials)
    return accounts


def _channel_auth(channel_id: str, made_for_kids: bool) -> dict:
    if not channel_id or type(made_for_kids) is not bool:
        raise YouTubeError("Select a channel and explicitly set the audience.")
    headers = _auth()
    # A normal videos.insert targets the OAuth identity, not a body channelId.
    if [c["id"] for c in _channels(headers)] != [channel_id]:
        raise YouTubeError("The connected channel does not match the selected channel.")
    return headers


def upload_private(video_path: Path, metadata: dict, channel_id: str, made_for_kids: bool) -> str:
    """Start one private upload. Record the ID before polling video_status."""
    title, description = metadata["title"], metadata["description"]
    if (not title.strip() or len(title) > 100 or len(description.encode("utf-8")) > 5000
            or re.search("[<>]", title + description)):
        raise ValueError("Invalid YouTube title or description.")
    headers = _channel_auth(channel_id, made_for_kids)
    body = {
        "snippet": {
            "title": title, "description": description, "categoryId": "27",
            "defaultLanguage": "en", "defaultAudioLanguage": "en",
        },
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": made_for_kids},
    }
    with video_path.open("rb") as video:
        size = os.fstat(video.fileno()).st_size
        if not size:
            raise ValueError("The Short is empty.")
        session = _request(
            "POST", UPLOAD, params={"uploadType": "resumable", "part": "snippet,status",
                                    "notifySubscribers": "false"},
            headers={**headers, "X-Upload-Content-Type": "video/mp4",
                     "X-Upload-Content-Length": str(size)}, json=body,
        )
        location = session.headers.get("Location", "")
        url = urlsplit(location)
        if (url.scheme != "https" or url.netloc not in {"youtube.googleapis.com", "www.googleapis.com"}
                or url.path != "/upload/youtube/v3/videos"):
            raise YouTubeError("Unexpected YouTube upload destination.")
        result = _request(
            "PUT", location, headers={**headers, "Content-Type": "video/mp4"},
            data=video, timeout=300,
        )
    return _video_id(_body(result).get("id"))


def _video(video_id, headers):
    params = {"part": "snippet,status,processingDetails", "id": _video_id(video_id)}
    page = _body(_request("GET", f"{DATA}/videos", headers=headers, params=params))
    items = page.get("items", [])
    if len(items) != 1 or items[0].get("id") != video_id:
        raise YouTubeError("Cannot find that video with this channel.")
    return items[0]


def _status(video):
    status = video["status"]
    audience = status.get("selfDeclaredMadeForKids")
    if type(audience) is not bool or status.get("madeForKids", audience) is not audience:
        raise YouTubeError("YouTube audience is unknown or differs from the declaration.")
    processing = video.get("processingDetails", {}).get("processingStatus", "unknown")
    if status.get("uploadStatus") in ("deleted", "failed", "rejected"):
        processing = "failed"
    elif processing == "succeeded" and status.get("uploadStatus") != "processed":
        processing = "processing"
    return {
        "channel_id": video["snippet"]["channelId"], "privacy": status["privacyStatus"],
        "processing": processing, "made_for_kids": audience,
    }


def video_status(video_id: str) -> dict:
    return _status(_video(video_id, _auth()))


def make_public(video_id: str, channel_id: str, made_for_kids: bool) -> None:
    """Change visibility only for a completed, unscheduled private upload."""
    headers = _channel_auth(channel_id, made_for_kids)
    video = _video(video_id, headers)
    status = video["status"]
    expected = {"channel_id": channel_id, "privacy": "private", "processing": "succeeded",
                "made_for_kids": made_for_kids}
    if _status(video) != expected or status.get("publishAt"):
        raise YouTubeError("Channel, audience, visibility, schedule or processing check failed.")
    # videos.update resets omitted writable properties in the status part.
    keep = ("embeddable", "license", "publicStatsViewable", "containsSyntheticMedia")
    change = {k: status[k] for k in keep if k in status}
    change.update(privacyStatus="public", selfDeclaredMadeForKids=made_for_kids)
    response = _body(_request(
        "PUT", f"{DATA}/videos", headers=headers, params={"part": "status"},
        json={"id": video_id, "status": change},
    ))
    if response.get("id") != video_id or response.get("status", {}).get("privacyStatus") != "public":
        raise YouTubeError("YouTube did not confirm publication. Check the video in Studio.")


def analytics(video_id: str, start: str, end: str) -> dict:
    """Opening retention is audienceWatchRatio at 10% elapsed, as a percentage."""
    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError("The analytics date range is reversed.")
    headers = _auth()
    common = {"ids": "channel==MINE", "startDate": start, "endDate": end,
              "filters": f"video=={_video_id(video_id)}"}

    def report(**options):
        page = _body(_request("GET", REPORTS, headers=headers, params={**common, **options}))
        names = [column["name"] for column in page.get("columnHeaders", [])]
        return [dict(zip(names, row, strict=True)) for row in page.get("rows", [])]

    summary = report(metrics="views,shares,averageViewPercentage")
    stats = summary[0] if summary else {}
    curve = report(metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio")
    opening = next((row.get("audienceWatchRatio") for row in curve
                    if float(row["elapsedVideoTimeRatio"]) == 0.1), None)
    return {
        "views": stats.get("views"),
        "shares": stats.get("shares"),
        "average_view_percentage": stats.get("averageViewPercentage"),
        "opening_retention": round(float(opening) * 100, 2) if opening is not None else None,
    }
