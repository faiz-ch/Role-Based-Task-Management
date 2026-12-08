"""
Sends meeting emails in the background (after the API has answered).
Each function opens its own database session.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import AsyncSessionLocal
from app.models.user import User
from app.models.zoom_meeting import MeetingSeries, ZoomMeeting
from app.services import meeting_emails as E
from app.services.email import send_email
from app.services.meetings_core import load_meeting, schedule_text

log = logging.getLogger(__name__)


async def _emails(db, user_ids) -> list[str]:
    if not user_ids:
        return []
    r = await db.execute(select(User.email).where(User.id.in_(list(user_ids)), User.is_active.is_(True)))
    return [e for (e,) in r if e]


async def _send(addresses: list[str], subject: str, body: str) -> None:
    for a in addresses:
        try:
            await send_email(a, subject, body)
        except Exception as e:  # one bad address must not stop the rest
            log.warning("meeting email to %s failed: %s", a, e)


async def invited(meeting_id: int, user_ids: list[int]) -> None:
    async with AsyncSessionLocal() as db:
        m = await load_meeting(db, meeting_id)
        if not m:
            return
        subject, body = E.invited(m, m.creator.name if m.creator else "The organiser")
        await _send(await _emails(db, [u for u in user_ids if u != m.created_by]), subject, body)


async def updated(meeting_id: int, user_ids: list[int], changes: list[str]) -> None:
    async with AsyncSessionLocal() as db:
        m = await load_meeting(db, meeting_id)
        if not m:
            return
        subject, body = E.updated(m, changes)
        await _send(await _emails(db, user_ids), subject, body)


async def removed(meeting_id: int, user_ids: list[int]) -> None:
    async with AsyncSessionLocal() as db:
        m = await load_meeting(db, meeting_id)
        if not m:
            return
        subject, body = E.removed(m)
        await _send(await _emails(db, user_ids), subject, body)


async def cancelled(meeting_id: int) -> None:
    async with AsyncSessionLocal() as db:
        m = await load_meeting(db, meeting_id)
        if not m:
            return
        subject, body = E.cancelled(m)
        await _send(await _emails(db, [i.user_id for i in m.invitees if i.user_id != m.created_by]), subject, body)


async def series_invited(series_id: int, user_ids: list[int] | None = None) -> None:
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(MeetingSeries).options(selectinload(MeetingSeries.creator), selectinload(MeetingSeries.meetings))
                              .where(MeetingSeries.id == series_id))).scalar_one_or_none()
        if not s:
            return
        upcoming = [m for m in s.meetings if m.status == "Scheduled"]
        nxt = await load_meeting(db, upcoming[0].id) if upcoming else None
        if user_ids is None:
            user_ids = [i.user_id for i in (nxt.invitees if nxt else [])]
        subject, body = E.series_invited(s, nxt, s.creator.name if s.creator else "The organiser", schedule_text(s))
        await _send(await _emails(db, [u for u in user_ids if u != s.created_by]), subject, body)


async def series_changed(series_id: int, text: str, user_ids: list[int]) -> None:
    async with AsyncSessionLocal() as db:
        s = (await db.execute(select(MeetingSeries).options(selectinload(MeetingSeries.meetings)).where(MeetingSeries.id == series_id))).scalar_one_or_none()
        if not s:
            return
        upcoming = [m for m in s.meetings if m.status == "Scheduled"]
        nxt = await load_meeting(db, upcoming[0].id) if upcoming else None
        subject, body = E.series_changed(s, text, nxt)
        await _send(await _emails(db, [u for u in user_ids if u != s.created_by]), subject, body)


async def minutes(meeting_id: int) -> None:
    async with AsyncSessionLocal() as db:
        m = await load_meeting(db, meeting_id)
        if not m:
            return
        decisions = [d.strip() for a in m.agenda_items for d in (a.decisions or "").splitlines() if d.strip()]
        acts = [(a.text, a.owner.name if a.owner else "Unassigned", a.due_date.strftime("%d %b") if a.due_date else "") for a in m.actions]
        subject, body = E.minutes_published(m, decisions, acts)
        await _send(await _emails(db, [i.user_id for i in m.invitees]), subject, body)


async def reminder(m: ZoomMeeting, soon: bool, db) -> None:
    """Called by the background job with an already-loaded meeting."""
    subject, body = E.reminder(m, soon)
    await _send(await _emails(db, [i.user_id for i in m.invitees]), subject, body)
