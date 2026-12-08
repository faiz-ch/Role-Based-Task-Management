"""
Shared meeting logic used by the API routes, the Zoom webhook and the background job.

- Who may see / manage a meeting
- The Zoom time-clash rule (one licensed account = one meeting at a time)
- Repeating-meeting dates and their invitees
- Pulling status, attendance, recordings and the transcript from Zoom
"""
import calendar
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.deps import can_schedule_meeting, get_scope_pairs, has_permission, is_admin
from app.models.project import Project, ProjectTeam
from app.models.user import User
from app.models.zoom_meeting import (
    MeetingAction, MeetingAgendaItem, MeetingSeries, MeetingSeriesAudience, MeetingSeriesPerson,
    MeetingTranscript, ZoomMeeting, ZoomMeetingInvitee, ZoomMeetingParticipant, ZoomMeetingRecording,
    ZoomMeetingStatus,
)
from app.services.zoom import ZoomError, get_zoom_client, host_emails, parse_vtt, zoom_configured

log = logging.getLogger(__name__)

ACTIVE = (ZoomMeetingStatus.SCHEDULED.value, ZoomMeetingStatus.STARTED.value)
HORIZON_DAYS = 62  # repeating meetings: dates are created this far ahead (and topped up hourly)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def tzinfo(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Karachi")
    except Exception:
        return ZoneInfo("Asia/Karachi")


def end_of(m: ZoomMeeting) -> datetime:
    return m.scheduled_start + timedelta(minutes=m.duration_minutes)


# ---------------------------------------------------------------- loading
def meeting_options():
    return (
        selectinload(ZoomMeeting.project).selectinload(Project.team_members).selectinload(ProjectTeam.user),
        selectinload(ZoomMeeting.project).selectinload(Project.stations),
        selectinload(ZoomMeeting.project).selectinload(Project.departments),
        selectinload(ZoomMeeting.project).selectinload(Project.lead),
        selectinload(ZoomMeeting.series).selectinload(MeetingSeries.audience),
        selectinload(ZoomMeeting.invitees).selectinload(ZoomMeetingInvitee.user),
        selectinload(ZoomMeeting.participants),
        selectinload(ZoomMeeting.recordings),
        selectinload(ZoomMeeting.agenda_items).selectinload(MeetingAgendaItem.presenter),
        selectinload(ZoomMeeting.actions).selectinload(MeetingAction.owner),
        selectinload(ZoomMeeting.actions).selectinload(MeetingAction.task),
        selectinload(ZoomMeeting.transcript),
        selectinload(ZoomMeeting.creator),
        selectinload(ZoomMeeting.linked_project),
    )


async def load_meeting(db: AsyncSession, meeting_id: int) -> ZoomMeeting | None:
    r = await db.execute(select(ZoomMeeting).options(*meeting_options()).where(ZoomMeeting.id == meeting_id))
    return r.scalar_one_or_none()


# ---------------------------------------------------------------- access
def series_pairs(series: MeetingSeries | None) -> set[tuple[int, int]]:
    return {(a.station_id, a.department_id) for a in (series.audience if series else [])}


def can_manage_department_pairs(user: User, pairs: set[tuple[int, int]]) -> bool:
    """Admin, or 'Manage meetings' with every chosen department inside the person's scope."""
    if is_admin(user):
        return True
    if not has_permission(user, "meeting:manage"):
        return False
    scope = get_scope_pairs(user)
    return scope is None or (bool(pairs) and pairs <= scope)


def is_organiser(user: User, m: ZoomMeeting) -> bool:
    return m.created_by == user.id or (m.series is not None and m.series.created_by == user.id)


def can_manage_meeting(user: User, m: ZoomMeeting) -> bool:
    """Edit, cancel, take attendance, write minutes."""
    if is_admin(user) or is_organiser(user, m):
        return True
    if m.project is not None:
        return can_schedule_meeting(user, m.project)
    if m.series is not None:
        return can_manage_department_pairs(user, series_pairs(m.series))
    return False


def can_view_meeting(user: User, m: ZoomMeeting) -> bool:
    """Agreed rule: people invited, the organiser, the project lead and Admin (plus whoever may manage it)."""
    if is_admin(user) or is_organiser(user, m):
        return True
    if any(i.user_id == user.id for i in m.invitees):
        return True
    if m.project is not None and m.project.lead_id == user.id:
        return True
    return can_manage_meeting(user, m)


# ---------------------------------------------------------------- Zoom time clash
async def zoom_conflict(db: AsyncSession, host: str, start: datetime, minutes: int, exclude_id: int | None) -> ZoomMeeting | None:
    """Another active Zoom meeting on this host whose time (plus the gap) touches [start, start+minutes+gap)."""
    gap = max(0, settings.ZOOM_MEETING_GAP_MINUTES)
    new_end = start + timedelta(minutes=minutes + gap)
    their_end = ZoomMeeting.scheduled_start + func.make_interval(0, 0, 0, 0, 0, ZoomMeeting.duration_minutes + gap)
    hosts = host_emails()
    host_cond = ZoomMeeting.zoom_host_email == host
    if hosts and host == hosts[0]:
        host_cond = or_(host_cond, ZoomMeeting.zoom_host_email.is_(None))  # meetings made before this update
    q = (select(ZoomMeeting)
         .where(ZoomMeeting.meeting_type == "zoom", ZoomMeeting.status.in_(ACTIVE), ZoomMeeting.cancelled_at.is_(None),
                ZoomMeeting.zoom_meeting_id.is_not(None), host_cond,
                ZoomMeeting.scheduled_start < new_end, their_end > start)
         .order_by(ZoomMeeting.scheduled_start).limit(1))
    if exclude_id:
        q = q.where(ZoomMeeting.id != exclude_id)
    return (await db.execute(q)).scalar_one_or_none()


async def pick_zoom_host(db: AsyncSession, start: datetime, minutes: int, exclude_id: int | None = None):
    """(free host email, None) or (None, the meeting that blocks the first host)."""
    first_block = None
    for host in host_emails():
        c = await zoom_conflict(db, host, start, minutes, exclude_id)
        if c is None:
            return host, None
        first_block = first_block or c
    return None, first_block


def clash_message(block: ZoomMeeting | None, viewer: User | None, tz: str) -> str:
    if block is None:
        return "No Zoom account is set up for meetings. Ask the administrator to set ZOOM_HOST_EMAILS."
    s, e = block.scheduled_start.astimezone(tzinfo(tz)), end_of(block).astimezone(tzinfo(tz))
    gap = settings.ZOOM_MEETING_GAP_MINUTES
    title = f' ("{block.title}")' if viewer is not None and can_view_meeting(viewer, block) else " (another meeting)"
    nxt = (e + timedelta(minutes=gap)).strftime("%H:%M")
    return (f"Zoom is already booked from {s:%H:%M} to {e:%H:%M} on {s:%a %d %b}{title}. "
            f"Only one Zoom meeting can run at a time; the next can start at {nxt}. Please choose another time.")


# ---------------------------------------------------------------- repeating dates
def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date | None:
    days = [d for d in calendar.Calendar().itermonthdates(year, month) if d.month == month and d.weekday() == weekday]
    if not days:
        return None
    return days[min(nth, len(days)) - 1] if nth < 5 else days[-1]


def series_dates(s: MeetingSeries, start: date, until: date) -> list[date]:
    """All meeting dates of a series between start and until (inclusive)."""
    out: list[date] = []
    last = min(until, s.end_date) if s.end_date else until
    if s.repeat == "none":
        return [s.start_date] if start <= s.start_date <= last else []
    if s.repeat in ("weekly", "biweekly"):
        step = 7 if s.repeat == "weekly" else 14
        d = s.start_date
        if d < start:
            d += timedelta(days=((start - d).days + step - 1) // step * step)
        while d <= last:
            out.append(d)
            d += timedelta(days=step)
        return out
    if s.repeat == "monthly":  # same weekday of the month as the first date ("first Saturday")
        nth = (s.start_date.day - 1) // 7 + 1
        wd = s.start_date.weekday()
        y, m = s.start_date.year, s.start_date.month
        while True:
            d = _nth_weekday(y, m, wd, nth)
            if d and d > last:
                break
            if d and d >= start and d >= s.start_date:
                out.append(d)
            m += 1
            if m > 12:
                y, m = y + 1, 1
            if date(y, m, 1) > last:
                break
        return out
    return out


def schedule_text(s: MeetingSeries) -> str:
    wd = s.start_date.strftime("%A")
    t = s.start_time
    if s.repeat == "weekly":
        base = f"Every {wd} at {t}"
    elif s.repeat == "biweekly":
        base = f"Every 2 weeks on {wd} at {t}"
    elif s.repeat == "monthly":
        nth = (s.start_date.day - 1) // 7 + 1
        base = f"Monthly on the {['first', 'second', 'third', 'fourth', 'last'][min(nth, 5) - 1]} {wd} at {t}"
    else:
        return f"Once, {s.start_date:%a %d %b %Y} at {t}"
    return base + (f", until {s.end_date:%d %b %Y}" if s.end_date else "")


def local_start(s: MeetingSeries, d: date) -> datetime:
    hh, mm = (int(x) for x in s.start_time.split(":"))
    return datetime.combine(d, time(hh, mm), tzinfo=tzinfo(s.timezone)).astimezone(timezone.utc)


async def audience_user_ids(db: AsyncSession, pairs: set[tuple[int, int]], add: set[int], remove: set[int]) -> set[int]:
    ids: set[int] = set()
    if pairs:
        cond = or_(*[and_(User.station_id == st, User.department_id == dp) for st, dp in pairs])
        r = await db.execute(select(User.id).where(User.is_active.is_(True), cond))
        ids = {row[0] for row in r}
    if add:
        r = await db.execute(select(User.id).where(User.is_active.is_(True), User.id.in_(add)))
        ids |= {row[0] for row in r}
    return ids - remove


async def series_people(db: AsyncSession, s: MeetingSeries) -> set[int]:
    add = {p.user_id for p in s.people if p.mode == "add"}
    remove = {p.user_id for p in s.people if p.mode == "remove"}
    return await audience_user_ids(db, series_pairs(s), add, remove)


async def refresh_series_invitees(db: AsyncSession, m: ZoomMeeting, s: MeetingSeries) -> None:
    """Decision E: future dates follow the departments. Hand-added people stay."""
    want = await series_people(db, s)
    have = {i.user_id: i for i in m.invitees}
    for uid, inv in list(have.items()):
        if inv.source == "series" and uid not in want:
            await db.delete(inv)
    for uid in want - set(have):
        db.add(ZoomMeetingInvitee(meeting_id=m.id, user_id=uid, source="series"))


async def create_zoom_for(db: AsyncSession, m: ZoomMeeting, viewer: User | None) -> str | None:
    """Give a meeting its Zoom link if a host is free. Returns a clash message or None."""
    if m.meeting_type != "zoom":
        return None
    if not zoom_configured():
        m.clash_note = "Zoom is not set up on the server, so this meeting has no Zoom link yet."
        return m.clash_note
    host, block = await pick_zoom_host(db, m.scheduled_start, m.duration_minutes, exclude_id=m.id)
    if host is None:
        m.clash_note = clash_message(block, viewer, m.timezone)
        return m.clash_note
    data = await get_zoom_client().create_meeting(host, m.title, m.scheduled_start, m.duration_minutes, m.agenda, m.recording_enabled)
    m.zoom_meeting_id, m.zoom_meeting_uuid, m.join_url, m.zoom_host_email = data["id"], data["uuid"], data["join_url"], host
    m.clash_note = None
    return None


async def extend_series(db: AsyncSession, s: MeetingSeries, viewer: User | None = None) -> list[ZoomMeeting]:
    """Create the series' dates up to the horizon. New dates get invitees, agenda points and (if free) Zoom."""
    if not s.is_active:
        return []
    today = datetime.now(tzinfo(s.timezone)).date()
    start = max(s.start_date, (s.generated_until + timedelta(days=1)) if s.generated_until else s.start_date)
    until = today + timedelta(days=HORIZON_DAYS)
    made: list[ZoomMeeting] = []
    people = await series_people(db, s)
    points = [l.strip(" -•\t") for l in (s.agenda or "").splitlines() if l.strip(" -•\t")]
    for d in series_dates(s, start, until):
        st = local_start(s, d)
        if st <= now_utc():
            continue
        m = ZoomMeeting(series_id=s.id, title=s.title, agenda=s.agenda, scheduled_start=st, duration_minutes=s.duration_minutes,
                        timezone=s.timezone, meeting_type=s.meeting_type, venue=s.venue, recording_enabled=s.recording_enabled,
                        created_by=s.created_by, status=ZoomMeetingStatus.SCHEDULED.value,
                        check_after=st + timedelta(minutes=s.duration_minutes + 60))
        db.add(m)
        await db.flush()
        for uid in people:
            db.add(ZoomMeetingInvitee(meeting_id=m.id, user_id=uid, source="series"))
        for i, p in enumerate(points):
            db.add(MeetingAgendaItem(meeting_id=m.id, position=i, title=p[:300]))
        try:
            await create_zoom_for(db, m, viewer)
        except ZoomError as e:
            m.clash_note = f"Zoom could not create this meeting: {e.message[:200]}"
        made.append(m)
    s.generated_until = max(until if not s.end_date else min(until, s.end_date), s.generated_until or until)
    return made


# ---------------------------------------------------------------- pulling data from Zoom
def _parse_dt(v) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


async def sync_participants(db: AsyncSession, m: ZoomMeeting) -> bool:
    ref = m.zoom_meeting_uuid or (str(m.zoom_meeting_id) if m.zoom_meeting_id else None)
    if not ref:
        return False
    try:
        data = await get_zoom_client().get_past_participants(ref)
    except ZoomError as e:
        log.info("participants not available for meeting %s: %s", m.id, e.message)
        return False
    emails = {e.lower(): uid for uid, e in (await db.execute(select(User.id, User.email))).all() if e}
    await db.execute(delete(ZoomMeetingParticipant).where(ZoomMeetingParticipant.meeting_id == m.id))
    for p in data:
        em = (p.get("user_email") or "").lower()
        db.add(ZoomMeetingParticipant(meeting_id=m.id, user_id=emails.get(em) if em else None, name=p.get("name"),
                                      email=p.get("user_email"), join_time=_parse_dt(p.get("join_time")),
                                      leave_time=_parse_dt(p.get("leave_time")), duration_seconds=p.get("duration", 0)))
    joins = [t for t in (_parse_dt(p.get("join_time")) for p in data) if t]
    leaves = [t for t in (_parse_dt(p.get("leave_time")) for p in data) if t]
    if joins and not m.actual_start:
        m.actual_start = min(joins)
    if leaves and not m.actual_end:
        m.actual_end = max(leaves)
    if m.actual_start and m.actual_end:
        m.actual_duration_minutes = int((m.actual_end - m.actual_start).total_seconds() // 60)
    m.participants_synced_at = now_utc()
    return True


def recording_expiry(m: ZoomMeeting, payload_obj: dict | None = None) -> datetime:
    auto = _parse_dt((payload_obj or {}).get("auto_delete_date"))
    if auto:
        return auto
    base = max((r.recording_end for r in m.recordings if r.recording_end), default=None) or m.actual_end or end_of(m)
    return base + timedelta(days=settings.ZOOM_RECORDING_KEEP_DAYS)


async def save_recording_files(db: AsyncSession, m: ZoomMeeting, obj: dict, download_token: str | None = None) -> None:
    """Store Zoom's list of files; save the transcript text in our database."""
    existing = {r.zoom_file_id for r in m.recordings}
    transcript_file = None
    for f in obj.get("recording_files", []) or []:
        ftype = (f.get("file_type") or "").upper()
        if ftype == "TRANSCRIPT" or f.get("recording_type") == "audio_transcript":
            transcript_file = f
        fid = f.get("id") or f.get("file_id")
        if not fid or fid in existing:
            continue
        rec = ZoomMeetingRecording(meeting_id=m.id, zoom_file_id=fid, file_type=f.get("file_type"),
                                   recording_type=f.get("recording_type"), file_size_bytes=f.get("file_size"),
                                   download_url=f.get("download_url"), play_url=f.get("play_url"),
                                   recording_start=_parse_dt(f.get("recording_start")), recording_end=_parse_dt(f.get("recording_end")))
        db.add(rec)
        m.recordings.append(rec)
        existing.add(fid)
    m.recording_expires_at = recording_expiry(m, obj)
    if transcript_file and transcript_file.get("download_url") and m.transcript is None:
        try:
            text = await get_zoom_client().download_text(transcript_file["download_url"], download_token or obj.get("download_token"))
            if "-->" in text:
                m.transcript = MeetingTranscript(meeting_id=m.id, vtt=text, entries=parse_vtt(text))
        except ZoomError as e:
            log.info("transcript download failed for meeting %s: %s", m.id, e.message)


async def fetch_recordings(db: AsyncSession, m: ZoomMeeting) -> None:
    ref = m.zoom_meeting_uuid or (str(m.zoom_meeting_id) if m.zoom_meeting_id else None)
    if not ref or not m.recording_enabled:
        return
    try:
        obj = await get_zoom_client().get_meeting_recordings(ref)
    except ZoomError as e:
        log.info("recordings not available for meeting %s: %s", m.id, e.message)
        return
    if obj:
        await save_recording_files(db, m, obj)


async def post_meeting_check(db: AsyncSession, m: ZoomMeeting) -> str:
    """The one check after a meeting's planned end (+1 h). Returns what happened."""
    if m.status not in ACTIVE and not (m.status == ZoomMeetingStatus.ENDED.value and m.recording_enabled and m.transcript is None):
        m.check_after = None
        return "skip"
    if m.status == ZoomMeetingStatus.ENDED.value:  # held already; one more try for the transcript
        await fetch_recordings(db, m)
        m.check_after = None
        return "transcript"
    if m.meeting_type == "physical":
        m.status = ZoomMeetingStatus.ENDED.value  # organiser can change it to "Not held"
        m.check_after = None
        return "held"
    if not m.zoom_meeting_id:
        m.status = ZoomMeetingStatus.NOT_HELD.value
        m.check_after = None
        return "not_held"
    try:
        past = await get_zoom_client().get_past_meeting(str(m.zoom_meeting_id))
    except ZoomError:
        m.check_attempts = (m.check_attempts or 0) + 1
        m.check_after = now_utc() + timedelta(minutes=15) if m.check_attempts < 2 else None
        return "retry"
    if past is None:
        m.status = ZoomMeetingStatus.NOT_HELD.value
        m.check_after = None
        return "not_held"
    m.status = ZoomMeetingStatus.ENDED.value
    m.actual_start = m.actual_start or _parse_dt(past.get("start_time"))
    m.actual_end = m.actual_end or _parse_dt(past.get("end_time"))
    if m.actual_start and m.actual_end:
        m.actual_duration_minutes = int((m.actual_end - m.actual_start).total_seconds() // 60)
    await sync_participants(db, m)
    await fetch_recordings(db, m)
    # no transcript yet: Zoom may still be making it; look once more in 3 hours
    m.check_after = now_utc() + timedelta(hours=3) if (m.recording_enabled and m.transcript is None) else None
    return "held"
