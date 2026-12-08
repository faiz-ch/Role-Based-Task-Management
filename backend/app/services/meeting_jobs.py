"""
Meeting background job: runs inside the backend every minute.

Each round asks OUR database a few small questions. Zoom is only contacted for a
meeting whose planned end + 1 hour has passed (one check per meeting).

1. Reminders: 24 hours and 15 minutes before (emails).
2. After-meeting check: "did it happen?" -> Held / Not held, attendance, transcript.
3. Repeating meetings: create dates up to ~2 months ahead (hourly).

A Postgres advisory lock makes sure only one backend process does the work,
even if several are running.
"""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select, text

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.zoom_meeting import MeetingSeries, ZoomMeeting, ZoomMeetingStatus
from app.services import meeting_notify
from app.services.meetings_core import (
    ACTIVE, extend_series, load_meeting, now_utc, post_meeting_check, refresh_series_invitees,
)

log = logging.getLogger(__name__)
LOCK_KEY = 842117
INTERVAL_SECONDS = 60
_last_series_run = None


async def _reminders(db) -> int:
    if not settings.MEETING_REMINDERS:
        return 0
    now = now_utc()
    sent = 0
    rows = (await db.execute(select(ZoomMeeting.id).where(
        ZoomMeeting.status == ZoomMeetingStatus.SCHEDULED.value, ZoomMeeting.cancelled_at.is_(None),
        ZoomMeeting.scheduled_start > now - timedelta(minutes=1),
        ZoomMeeting.scheduled_start <= now + timedelta(hours=24),
        (ZoomMeeting.reminder_day_sent_at.is_(None)) | (ZoomMeeting.reminder_soon_sent_at.is_(None)),
    ))).scalars().all()
    for mid in rows:
        m = await load_meeting(db, mid)
        if not m:
            continue
        left = m.scheduled_start - now
        made_ahead = m.scheduled_start - (m.created_at or now)
        if m.reminder_day_sent_at is None:
            if m.series is not None:  # decision E: the day before, invite whoever is in the departments now
                await refresh_series_invitees(db, m, m.series)
                await db.flush()
                m = await load_meeting(db, mid)
            # skip the 24-hour email for meetings made less than a day ahead (the invitation covers it)
            if made_ahead >= timedelta(hours=24) or m.series is not None:
                await meeting_notify.reminder(m, soon=False, db=db)
                sent += 1
            m.reminder_day_sent_at = now
        if m.reminder_soon_sent_at is None and left <= timedelta(minutes=15):
            if made_ahead >= timedelta(minutes=30) and left > timedelta(0):
                await meeting_notify.reminder(m, soon=True, db=db)
                sent += 1
            m.reminder_soon_sent_at = now
        await db.commit()
    return sent


async def _post_checks(db) -> int:
    now = now_utc()
    rows = (await db.execute(select(ZoomMeeting.id).where(
        ZoomMeeting.check_after.is_not(None), ZoomMeeting.check_after <= now,
        ZoomMeeting.status.in_(ACTIVE + (ZoomMeetingStatus.ENDED.value,)),
    ).limit(50))).scalars().all()
    for mid in rows:
        m = await load_meeting(db, mid)
        if not m:
            continue
        try:
            result = await post_meeting_check(db, m)
            log.info("meeting %s after-check: %s", mid, result)
        except Exception:
            log.exception("after-meeting check failed for meeting %s", mid)
            m.check_after = None
        await db.commit()
    return len(rows)


async def _series(db) -> None:
    global _last_series_run
    if _last_series_run and now_utc() - _last_series_run < timedelta(hours=1):
        return
    _last_series_run = now_utc()
    for sid in (await db.execute(select(MeetingSeries.id).where(MeetingSeries.is_active.is_(True)))).scalars().all():
        from sqlalchemy.orm import selectinload
        s = (await db.execute(select(MeetingSeries).options(selectinload(MeetingSeries.audience), selectinload(MeetingSeries.people))
                              .where(MeetingSeries.id == sid))).scalar_one()
        try:
            await extend_series(db, s)
            if s.end_date and s.end_date < now_utc().date():
                s.is_active = False
            await db.commit()
        except Exception:
            log.exception("could not extend meeting series %s", sid)
            await db.rollback()


async def run_once() -> dict:
    async with AsyncSessionLocal() as db:
        got = (await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar()
        if not got:
            return {"skipped": True}
        try:
            sent = await _reminders(db)
            checked = await _post_checks(db)
            await _series(db)
            return {"reminders": sent, "checked": checked}
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            await db.commit()


async def loop() -> None:
    await asyncio.sleep(10)  # let the app finish starting
    while True:
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("meeting job round failed")
        await asyncio.sleep(INTERVAL_SECONDS)
