"""
Zoom API service: meetings, participants, recordings and transcripts.
Server-to-Server OAuth with in-memory token caching.

All addresses come from settings (ZOOM_API_BASE / ZOOM_OAUTH_URL) so tests can
point them at a local fake Zoom.
"""
import asyncio
import base64
import hashlib
import hmac
import logging
from datetime import datetime, timezone, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class ZoomError(Exception):
    """Custom error for Zoom API failures."""
    def __init__(self, message: str, status_code: int | None = None, code: str | None = None):
        self.message = message
        self.status_code = status_code
        self.code = code
        super().__init__(message)


def host_emails() -> list[str]:
    """The company Zoom account(s) that host meetings, in order of preference."""
    raw = settings.ZOOM_HOST_EMAILS or settings.ZOOM_FALLBACK_HOST_EMAIL or ""
    return [e.strip() for e in raw.split(",") if e.strip()]


def zoom_configured() -> bool:
    return bool(settings.ZOOM_ACCOUNT_ID and settings.ZOOM_CLIENT_ID and settings.ZOOM_CLIENT_SECRET and host_emails())


def _enc_uuid(meeting_uuid: str) -> str:
    """Zoom needs a double-encoded UUID when it starts with / or contains //."""
    if meeting_uuid.startswith("/") or "//" in meeting_uuid:
        return quote(quote(meeting_uuid, safe=""), safe="")
    return quote(meeting_uuid, safe="")


class ZoomClient:
    """Zoom API client with OAuth token caching."""

    def __init__(self):
        self._access_token: str | None = None
        self._token_expires_at: datetime | None = None
        self._lock = asyncio.Lock()

    async def _get_token(self) -> str:
        async with self._lock:
            now = datetime.now(timezone.utc)
            if self._access_token and self._token_expires_at and now < self._token_expires_at - timedelta(minutes=1):
                return self._access_token
            if not settings.ZOOM_ACCOUNT_ID or not settings.ZOOM_CLIENT_ID or not settings.ZOOM_CLIENT_SECRET:
                raise ZoomError("Zoom not configured", status_code=503)
            auth_string = base64.b64encode(f"{settings.ZOOM_CLIENT_ID}:{settings.ZOOM_CLIENT_SECRET}".encode()).decode()
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    settings.ZOOM_OAUTH_URL,
                    params={"grant_type": "account_credentials", "account_id": settings.ZOOM_ACCOUNT_ID},
                    headers={"Authorization": f"Basic {auth_string}"},
                )
            if response.status_code != 200:
                raise ZoomError(f"Failed to get Zoom token: {response.text}", status_code=response.status_code)
            data = response.json()
            self._access_token = data["access_token"]
            self._token_expires_at = now + timedelta(seconds=data.get("expires_in", 3600))
            return self._access_token

    async def _request(self, method: str, path: str, **kw) -> httpx.Response:
        token = await self._get_token()
        url = path if path.startswith("http") else settings.ZOOM_API_BASE + path
        headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            return await client.request(method, url, headers=headers, **kw)

    @staticmethod
    def _meeting_settings(recording_enabled: bool) -> dict[str, Any]:
        """Agreed join rules: no waiting room, enter a few minutes early without the host,
        only signed-in (company) accounts, cloud recording when asked."""
        s: dict[str, Any] = {
            "auto_recording": "cloud" if recording_enabled else "none",
            "mute_upon_entry": True,
            "waiting_room": False,
            "join_before_host": True,
            "jbh_time": settings.ZOOM_JOIN_MINUTES_BEFORE,
        }
        if settings.ZOOM_REQUIRE_SIGNED_IN:
            s["meeting_authentication"] = True  # uses the account's default option (set it to your company domains)
        return s

    async def get_user(self, email: str) -> dict[str, Any] | None:
        """Zoom user in this account, or None. type 1 = Basic (free), 2 = Licensed."""
        r = await self._request("GET", f"/users/{quote(email, safe='@')}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ZoomError(f"Could not look up Zoom user: {r.text}", status_code=r.status_code)
        return r.json()

    async def create_meeting(self, host_email: str, title: str, start_time: datetime, duration_minutes: int,
                             agenda: str | None = None, recording_enabled: bool = True) -> dict[str, Any]:
        payload = {
            "topic": title[:200],
            "type": 2,  # scheduled meeting
            "start_time": start_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration": duration_minutes,
            "timezone": "UTC",
            "agenda": (agenda or "")[:2000],
            "settings": self._meeting_settings(recording_enabled),
        }
        r = await self._request("POST", f"/users/{quote(host_email, safe='@')}/meetings", json=payload)
        if r.status_code == 404:
            raise ZoomError(f"Zoom user not found: {host_email}", status_code=404, code="1001")
        if r.status_code != 201:
            raise ZoomError(f"Failed to create Zoom meeting: {r.text}", status_code=r.status_code)
        data = r.json()
        return {"id": data["id"], "uuid": data["uuid"], "join_url": data["join_url"]}

    async def update_meeting(self, meeting_id: int, title: str, start_time: datetime, duration_minutes: int,
                             agenda: str | None, recording_enabled: bool) -> None:
        payload = {
            "topic": title[:200],
            "start_time": start_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration": duration_minutes,
            "timezone": "UTC",
            "agenda": (agenda or "")[:2000],
            "settings": self._meeting_settings(recording_enabled),
        }
        r = await self._request("PATCH", f"/meetings/{meeting_id}", json=payload)
        if r.status_code not in (200, 204):
            raise ZoomError(f"Failed to update Zoom meeting: {r.text}", status_code=r.status_code)

    async def delete_meeting(self, meeting_id: int) -> None:
        r = await self._request("DELETE", f"/meetings/{meeting_id}")
        if r.status_code not in (204, 404):
            raise ZoomError(f"Failed to delete Zoom meeting: {r.text}", status_code=r.status_code)

    async def get_past_meeting(self, meeting_ref: str) -> dict[str, Any] | None:
        """Details of a meeting that took place, or None if it never started."""
        r = await self._request("GET", f"/past_meetings/{_enc_uuid(str(meeting_ref))}")
        if r.status_code in (404, 400):
            return None
        if r.status_code != 200:
            raise ZoomError(f"Failed to get past meeting: {r.text}", status_code=r.status_code)
        return r.json()

    async def get_past_participants(self, meeting_uuid: str) -> list[dict[str, Any]]:
        participants: list[dict[str, Any]] = []
        next_page_token = ""
        while True:
            params = {"page_size": "300"}
            if next_page_token:
                params["next_page_token"] = next_page_token
            r = await self._request("GET", f"/past_meetings/{_enc_uuid(meeting_uuid)}/participants", params=params)
            if r.status_code == 404:
                raise ZoomError("Zoom hasn't finished processing the meeting data", status_code=409)
            if r.status_code != 200:
                raise ZoomError(f"Failed to get Zoom participants: {r.text}", status_code=r.status_code)
            data = r.json()
            participants.extend(data.get("participants", []))
            next_page_token = data.get("next_page_token", "")
            if not next_page_token:
                break
        return participants

    async def get_meeting_recordings(self, meeting_uuid: str) -> dict[str, Any] | None:
        """The recording files of one meeting (video, audio, TRANSCRIPT…), or None."""
        r = await self._request("GET", f"/meetings/{_enc_uuid(meeting_uuid)}/recordings")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ZoomError(f"Failed to get recordings: {r.text}", status_code=r.status_code)
        return r.json()

    async def download_text(self, download_url: str, download_token: str | None = None) -> str:
        """Download a small text file (the transcript) from Zoom."""
        if download_token:
            sep = "&" if "?" in download_url else "?"
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
                r = await client.get(f"{download_url}{sep}access_token={download_token}")
        else:
            r = await self._request("GET", download_url)
        if r.status_code != 200:
            raise ZoomError(f"Failed to download from Zoom: {r.status_code}", status_code=r.status_code)
        return r.text

    async def stream_recording(self, download_url: str):
        r = await self._request("GET", download_url)
        if r.status_code != 200:
            raise ZoomError(f"Failed to stream Zoom recording: {r.text}", status_code=r.status_code)
        return r.aiter_bytes()


_zoom_client = ZoomClient()


def get_zoom_client() -> ZoomClient:
    return _zoom_client


def verify_webhook_signature(raw_body: bytes, timestamp: str, signature: str) -> bool:
    if not settings.ZOOM_WEBHOOK_SECRET_TOKEN:
        return False
    message = f"v0:{timestamp}:{raw_body.decode('utf-8')}"
    expected = "v0=" + hmac.new(settings.ZOOM_WEBHOOK_SECRET_TOKEN.encode(), message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def parse_vtt(text: str) -> list[dict[str, Any]]:
    """Zoom transcript (WebVTT) -> [{start: seconds, speaker, text}].
    Lines look like:  00:01:02.500 --> 00:01:05.000  /  Ali Raza: we start with the budget"""
    entries: list[dict[str, Any]] = []
    blocks = text.replace("\r\n", "\n").split("\n\n")
    for block in blocks:
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        ts = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if ts is None:
            continue
        start = lines[ts].split("-->")[0].strip()
        try:
            parts = start.replace(",", ".").split(":")
            secs = float(parts[-1]) + int(parts[-2]) * 60 + (int(parts[-3]) * 3600 if len(parts) > 2 else 0)
        except (ValueError, IndexError):
            secs = 0.0
        body = " ".join(lines[ts + 1:])
        if not body:
            continue
        speaker = None
        if ": " in body and len(body.split(": ", 1)[0]) <= 60:
            speaker, body = body.split(": ", 1)
        entries.append({"start": round(secs, 1), "speaker": speaker, "text": body})
    return entries
