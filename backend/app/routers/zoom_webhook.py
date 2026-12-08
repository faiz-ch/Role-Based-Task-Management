"""
Zoom webhook router for handling meeting events.
"""
import asyncio
import hashlib
import hmac
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.zoom_meeting import ZoomMeeting, ZoomMeetingRecording, ZoomMeetingStatus
from app.services.zoom import verify_webhook_signature
from app.services.meetings_core import load_meeting, save_recording_files, sync_participants

router = APIRouter(prefix="/zoom", tags=["zoom"])


@router.post("/webhook")
async def zoom_webhook(request: Request, background_tasks: BackgroundTasks):
    """Handle Zoom webhook events."""
    raw_body = await request.body()
    timestamp = request.headers.get("x-zm-request-timestamp", "")
    signature = request.headers.get("x-zm-signature", "")

    # Check if webhook is configured
    if not settings.ZOOM_WEBHOOK_SECRET_TOKEN:
        raise HTTPException(status_code=503, detail="Zoom webhook not configured")

    # Parse JSON
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    event_type = payload.get("event", "")
    # Zoom puts the event details under "payload":
    #   {"event": "...", "event_ts": 1700000000000, "payload": {"plainToken": ...} or {"object": {...}}}
    event_data = payload.get("payload") or {}

    # URL validation challenge (Zoom "Validate" button)
    if event_type == "endpoint.url_validation":
        plain_token = event_data.get("plainToken") or payload.get("plainToken", "")
        if not plain_token:
            raise HTTPException(status_code=400, detail="Missing plainToken")

        encrypted_token = hmac.new(
            settings.ZOOM_WEBHOOK_SECRET_TOKEN.encode(),
            plain_token.encode(),
            hashlib.sha256,
        ).hexdigest()

        return {"plainToken": plain_token, "encryptedToken": encrypted_token}

    # Verify signature for other events
    if not verify_webhook_signature(raw_body, timestamp, signature):
        raise HTTPException(status_code=403, detail="Invalid signature")

    # Reject old requests (5 minutes). The x-zm-request-timestamp header is in
    # SECONDS (and is the value covered by the signature); event_ts in the body
    # is in MILLISECONDS, so it is only a fallback.
    try:
        ts = int(timestamp) if timestamp else int(payload.get("event_ts")) // 1000
        event_time = datetime.fromtimestamp(ts, tz=timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        raise HTTPException(status_code=400, detail="Invalid timestamp")
    if abs(datetime.now(timezone.utc) - event_time) > timedelta(minutes=5):
        raise HTTPException(status_code=403, detail="Timestamp too old")

    # Handle events (handlers receive the "payload" part, which holds "object")
    if event_type == "meeting.started":
        background_tasks.add_task(_handle_meeting_started, event_data)
    elif event_type == "meeting.ended":
        background_tasks.add_task(_handle_meeting_ended, event_data)
    elif event_type in ("recording.completed", "recording.transcript_completed"):
        background_tasks.add_task(_handle_recording, event_data, payload.get("download_token"))

    return {"status": "ok"}


def _meeting_id(event_data: dict) -> int | None:
    """Zoom sends the meeting id as a number or as text; the database column is a number."""
    raw = (event_data.get("object") or {}).get("id")
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


async def _find(db, event_data: dict) -> ZoomMeeting | None:
    zid = _meeting_id(event_data)
    if not zid:
        return None
    r = await db.execute(select(ZoomMeeting.id).where(ZoomMeeting.zoom_meeting_id == zid).order_by(ZoomMeeting.id.desc()).limit(1))
    mid = r.scalar_one_or_none()
    return await load_meeting(db, mid) if mid else None


async def _handle_meeting_started(payload: dict) -> None:
    async with AsyncSessionLocal() as db:
        meeting = await _find(db, payload)
        if not meeting or meeting.status == ZoomMeetingStatus.CANCELLED.value:
            return
        meeting.status = ZoomMeetingStatus.STARTED.value
        meeting.actual_start = meeting.actual_start or datetime.now(timezone.utc)
        await db.commit()


async def _handle_meeting_ended(payload: dict) -> None:
    async with AsyncSessionLocal() as db:
        meeting = await _find(db, payload)
        if not meeting:
            return
        meeting.status = ZoomMeetingStatus.ENDED.value
        meeting.actual_end = datetime.now(timezone.utc)
        uuid = (payload.get("object") or {}).get("uuid")
        if uuid:
            meeting.zoom_meeting_uuid = uuid
        if meeting.actual_start:
            meeting.actual_duration_minutes = int((meeting.actual_end - meeting.actual_start).total_seconds() // 60)
        # the post-meeting check now only needs to pick up the transcript, if it hasn't arrived by then
        meeting.check_after = meeting.actual_end + timedelta(hours=1) if meeting.recording_enabled else None
        await db.commit()
        mid = meeting.id
    await _sync_with_retries(mid)


async def _sync_with_retries(meeting_id: int) -> None:
    """Zoom's attendee list can lag a few minutes after the end."""
    for delay in (0, 120, 300):
        if delay:
            await asyncio.sleep(delay)
        async with AsyncSessionLocal() as db:
            m = await load_meeting(db, meeting_id)
            if m and await sync_participants(db, m):
                await db.commit()


async def _handle_recording(payload: dict, download_token: str | None) -> None:
    """recording.completed (video + files) and recording.transcript_completed (the transcript)."""
    async with AsyncSessionLocal() as db:
        meeting = await _find(db, payload)
        if not meeting:
            return
        await save_recording_files(db, meeting, payload.get("object") or {}, download_token)
        await db.commit()
