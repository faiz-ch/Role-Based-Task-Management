"""
Meetings API (December 2026).

Project meetings (from a project's Meetings tab) and department meetings
(one-off or repeating, for chosen areas/stations/departments, Zoom or physical)
share one model: ZoomMeeting. A department meeting belongs to a MeetingSeries.

Agreed rules:
- Every Zoom meeting is hosted by the company Zoom account (ZOOM_HOST_EMAILS).
- No two Zoom meetings on one account at the same time (+ a gap after each).
- No waiting room; invitees can enter 5 minutes early; only signed-in company accounts.
- Who sees a meeting: people invited, the organiser, the project lead and Admin.
- Transcript kept in the PMS; the video stays on Zoom until its delete date.
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.deps import can_schedule_meeting, can_view_project, get_current_user, has_permission, is_admin
from app.database import get_db
from app.models.organization import Station
from app.models.project import Project, ProjectStatus, ProjectTeam
from app.models.task import TaskStatus
from app.models.user import User
from app.models.zoom_meeting import (
    MeetingAction, MeetingAgendaItem, MeetingSeries, MeetingSeriesAudience, MeetingSeriesPerson, MeetingTranscript,
    ZoomMeeting, ZoomMeetingInvitee, ZoomMeetingRecording, ZoomMeetingStatus,
)
from app.services import meeting_notify as notify
from app.services.activity_log import log_activity
from app.services.meetings_core import (
    ACTIVE, audience_user_ids, can_manage_department_pairs, can_manage_meeting, can_view_meeting, clash_message,
    create_zoom_for, end_of, extend_series, fetch_recordings, is_organiser, load_meeting, local_start, meeting_options, now_utc,
    pick_zoom_host, refresh_series_invitees, schedule_text, series_pairs, series_people, sync_participants, tzinfo,
)
from app.services.zoom import ZoomError, get_zoom_client, host_emails, zoom_configured

router = APIRouter(prefix="/meetings", tags=["meetings"])

TZ_DEFAULT = "Asia/Karachi"


# ---------------------------------------------------------------- schemas
class MeetingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=4000)
    start_time: datetime
    duration_minutes: int = Field(ge=5, le=480)
    timezone: str = TZ_DEFAULT
    recording_enabled: bool = True
    invitee_ids: list[int]


class MeetingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=4000)
    start_time: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    venue: str | None = Field(default=None, max_length=200)
    recording_enabled: bool | None = None
    invitee_ids: list[int] | None = None


class PairIn(BaseModel):
    station_id: int
    department_id: int


class SeriesCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=4000)  # one agenda point per line
    meeting_type: str = Field(pattern="^(zoom|physical)$")
    venue: str | None = Field(default=None, max_length=200)
    timezone: str = TZ_DEFAULT
    repeat: str = Field(pattern="^(none|weekly|biweekly|monthly)$")
    start_date: date
    start_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_minutes: int = Field(ge=5, le=480)
    end_date: date | None = None
    recording_enabled: bool = True
    pairs: list[PairIn] = []
    add_user_ids: list[int] = []
    remove_user_ids: list[int] = []


class SeriesUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=4000)
    venue: str | None = Field(default=None, max_length=200)
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    end_date: date | None = None
    clear_end_date: bool = False
    recording_enabled: bool | None = None
    pairs: list[PairIn] | None = None
    add_user_ids: list[int] | None = None
    remove_user_ids: list[int] | None = None


class AudiencePreview(BaseModel):
    pairs: list[PairIn] = []
    add_user_ids: list[int] = []
    remove_user_ids: list[int] = []


class AgendaItemIn(BaseModel):
    id: int | None = None
    title: str = Field(min_length=1, max_length=300)
    presenter_id: int | None = None
    minutes_allotted: int | None = Field(default=None, ge=1, le=480)
    discussion: str | None = Field(default=None, max_length=8000)
    decisions: str | None = Field(default=None, max_length=8000)


class ActionIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    owner_id: int | None = None
    due_date: date | None = None


class ActionUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=500)
    owner_id: int | None = None
    due_date: date | None = None
    clear_due_date: bool = False
    status: str | None = Field(default=None, pattern="^(Open|Done)$")
    task_id: int | None = None


class AttendanceIn(BaseModel):
    user_id: int
    attendance: str | None = Field(default=None, pattern="^(Present|Absent|Late|Excused)$")


class HeldIn(BaseModel):
    held: bool


class LinkProjectIn(BaseModel):
    project_id: int


# ---------------------------------------------------------------- helpers
def _iso(d):
    return d.isoformat() if d else None


def _person(u: User | None):
    return {"id": u.id, "name": u.name, "email": u.email} if u else None


def _action_out(a: MeetingAction, meeting: ZoomMeeting | None = None):
    task_done = a.task is not None and a.task.status == TaskStatus.DONE
    return {
        "id": a.id, "meeting_id": a.meeting_id, "text": a.text, "owner": _person(a.owner),
        "due_date": _iso(a.due_date), "status": "Done" if (a.status == "Done" or task_done) else "Open",
        "task": {"id": a.task.id, "title": a.task.title, "status": a.task.status.value} if a.task else None,
        "from_meeting": ({"id": meeting.id, "date": _iso(meeting.scheduled_start)} if meeting else None),
    }


def _summary(m: ZoomMeeting, viewer: User) -> dict:
    attended_ids = {p.user_id for p in m.participants if p.user_id}
    if m.meeting_type == "physical":
        attended_ids = {i.user_id for i in m.invitees if i.attendance in ("Present", "Late")}
    return {
        "id": m.id, "title": m.title, "meeting_type": m.meeting_type, "venue": m.venue,
        "project": {"id": m.project.id, "name": m.project.name} if m.project else None,
        "series": {"id": m.series.id, "title": m.series.title, "repeat": m.series.repeat} if m.series else None,
        "scheduled_start": _iso(m.scheduled_start), "duration_minutes": m.duration_minutes, "timezone": m.timezone,
        "status": m.status, "join_url": m.join_url if can_view_meeting(viewer, m) else None,
        "invitee_count": len(m.invitees), "attended_count": len({i.user_id for i in m.invitees} & attended_ids),
        "me_invited": any(i.user_id == viewer.id for i in m.invitees),
        "me_attended": viewer.id in attended_ids,
        "has_transcript": m.transcript is not None,
        "has_minutes": any((a.discussion or a.decisions) for a in m.agenda_items),
        "minutes_published": m.minutes_published_at is not None,
        "clash_note": m.clash_note, "recording_enabled": m.recording_enabled,
        "created_at": _iso(m.created_at), "cancelled_at": _iso(m.cancelled_at),
        "actual_start": _iso(m.actual_start), "actual_end": _iso(m.actual_end), "actual_duration_minutes": m.actual_duration_minutes,
    }


async def _carried_actions(db: AsyncSession, m: ZoomMeeting) -> list[dict]:
    """Open action items from earlier dates of the same repeating meeting."""
    if not m.series_id:
        return []
    r = await db.execute(
        select(MeetingAction, ZoomMeeting)
        .join(ZoomMeeting, MeetingAction.meeting_id == ZoomMeeting.id)
        .options(selectinload(MeetingAction.owner), selectinload(MeetingAction.task))
        .where(ZoomMeeting.series_id == m.series_id, ZoomMeeting.scheduled_start < m.scheduled_start,
               MeetingAction.status == "Open")
        .order_by(ZoomMeeting.scheduled_start, MeetingAction.id)
    )
    out = []
    for a, src in r.all():
        item = _action_out(a, src)
        if item["status"] == "Open":
            out.append(item)
    return out


async def _detail(db: AsyncSession, m: ZoomMeeting, viewer: User) -> dict:
    parts_by_user: dict[int, list] = {}
    for p in m.participants:
        if p.user_id:
            parts_by_user.setdefault(p.user_id, []).append(p)
    invitees = []
    for i in sorted(m.invitees, key=lambda x: (x.user.name if x.user else "")):
        ps = parts_by_user.get(i.user_id, [])
        attended = (i.attendance in ("Present", "Late")) if m.meeting_type == "physical" else bool(ps)
        invitees.append({
            "user_id": i.user_id, "name": i.user.name if i.user else "Unknown", "email": i.user.email if i.user else "",
            "source": i.source, "attendance": i.attendance, "attended": attended,
            "first_joined": _iso(min((p.join_time for p in ps if p.join_time), default=None)),
            "last_left": _iso(max((p.leave_time for p in ps if p.leave_time), default=None)),
            "total_duration_seconds": sum(p.duration_seconds or 0 for p in ps),
        })
    invited = {i.user_id for i in m.invitees}
    guests: dict[str, dict] = {}
    for p in m.participants:
        if p.user_id in invited:
            continue
        key = (p.email or p.name or "Unknown").lower()
        g = guests.setdefault(key, {"name": p.name, "email": p.email, "duration_seconds": 0, "join_time": None})
        g["duration_seconds"] += p.duration_seconds or 0
        if p.join_time and (g["join_time"] is None or _iso(p.join_time) < g["join_time"]):
            g["join_time"] = _iso(p.join_time)
    manage = can_manage_meeting(viewer, m)
    organiser = is_organiser(viewer, m) or is_admin(viewer)
    out = _summary(m, viewer)
    out.update({
        "agenda": m.agenda,
        "organiser": _person(m.creator),
        "invitees": invitees, "guests": list(guests.values()),
        "recordings": [{
            "id": r.id, "file_type": r.file_type, "recording_type": r.recording_type, "file_size_bytes": r.file_size_bytes,
            "play_url": r.play_url, "recording_start": _iso(r.recording_start), "recording_end": _iso(r.recording_end),
        } for r in m.recordings if (r.file_type or "").upper() not in ("TRANSCRIPT", "TIMELINE", "CC")],
        "recording_expires_at": _iso(m.recording_expires_at),
        "recording_expired": bool(m.recording_expires_at and m.recording_expires_at < now_utc()),
        "transcript": ({"entries": m.transcript.entries, "fetched_at": _iso(m.transcript.fetched_at)} if m.transcript else None),
        "agenda_items": [{
            "id": a.id, "position": a.position, "title": a.title, "presenter": _person(a.presenter),
            "minutes_allotted": a.minutes_allotted, "discussion": a.discussion, "decisions": a.decisions,
        } for a in m.agenda_items],
        "actions": [_action_out(a) for a in m.actions],
        "carried_actions": await _carried_actions(db, m),
        "minutes_published_at": _iso(m.minutes_published_at),
        "linked_project": {"id": m.linked_project.id, "name": m.linked_project.name} if m.linked_project else None,
        "series_info": ({"id": m.series.id, "title": m.series.title, "schedule": schedule_text(m.series), "is_active": m.series.is_active,
                         "pairs": [{"station_id": a.station_id, "department_id": a.department_id} for a in m.series.audience]}
                        if m.series else None),
        "can_manage": manage, "is_organiser": organiser,
        "can_edit": manage and m.status == ZoomMeetingStatus.SCHEDULED.value and m.scheduled_start > now_utc(),
        "host_key": settings.ZOOM_HOST_KEY if (organiser and m.meeting_type == "zoom" and settings.ZOOM_HOST_KEY) else None,
        "join_opens_at": _iso(m.scheduled_start - timedelta(minutes=settings.ZOOM_JOIN_MINUTES_BEFORE)),
    })
    return out


async def _get_meeting_or_404(db: AsyncSession, meeting_id: int, viewer: User, manage: bool = False) -> ZoomMeeting:
    m = await load_meeting(db, meeting_id)
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found")
    if manage and not can_manage_meeting(viewer, m):
        raise HTTPException(status_code=403, detail="Only the organiser, the project lead or Admin can change this meeting")
    if not can_view_meeting(viewer, m):
        raise HTTPException(status_code=403, detail="You were not invited to this meeting")
    return m


async def _active_user_ids(db: AsyncSession, ids) -> set[int]:
    if not ids:
        return set()
    r = await db.execute(select(User.id).where(User.id.in_(list(ids)), User.is_active.is_(True)))
    return {row[0] for row in r}


def _zoom_http_error(e: ZoomError) -> HTTPException:
    if e.status_code == 503:
        return HTTPException(status_code=503, detail="Zoom is not set up on the server")
    if e.status_code in (400, 401) and "scope" in (e.message or "").lower():
        return HTTPException(status_code=502, detail="The Zoom app is missing a permission. Ask the administrator to check the Zoom app's scopes.")
    return HTTPException(status_code=502, detail=f"Zoom refused the request: {e.message[:200]}")


# ---------------------------------------------------------------- general
@router.get("/zoom-status")
async def zoom_status(current_user: User = Depends(get_current_user)):
    return {
        "configured": zoom_configured(), "host_accounts": len(host_emails()),
        "gap_minutes": settings.ZOOM_MEETING_GAP_MINUTES, "join_minutes_before": settings.ZOOM_JOIN_MINUTES_BEFORE,
        "recording_keep_days": settings.ZOOM_RECORDING_KEEP_DAYS,
        "can_create_department_meetings": is_admin(current_user) or has_permission(current_user, "meeting:manage"),
    }


@router.get("/people")
async def search_people(q: str = "", limit: int = Query(30, ge=1, le=100), db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    """Anyone in the PMS can be invited: a light search over active users."""
    stmt = select(User).options(selectinload(User.department), selectinload(User.station)).where(User.is_active.is_(True))
    for word in q.split()[:4]:
        like = f"%{word}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.email.ilike(like), User.designation.ilike(like), User.employee_code.ilike(like)))
    rows = (await db.execute(stmt.order_by(User.name).limit(limit))).scalars().all()
    return [{"id": u.id, "name": u.name, "email": u.email, "designation": u.designation,
             "department": u.department.name if u.department else None, "station": (u.station.code or u.station.name) if u.station else None}
            for u in rows]


@router.get("")
async def my_meetings(
    when: str = Query("upcoming", pattern="^(upcoming|past|all)$"),
    project_id: int | None = None, series_id: int | None = None,
    status: str | None = None, kind: str | None = Query(None, pattern="^(project|department)$"),
    date_from: date | None = None, date_to: date | None = None,
    has_transcript: bool | None = None, q: str | None = None,
    limit: int = Query(200, ge=1, le=500),
    db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user),
):
    """Meetings the person may see: invited, organiser, project lead (Admin: all)."""
    stmt = select(ZoomMeeting).options(
        selectinload(ZoomMeeting.project).selectinload(Project.stations), selectinload(ZoomMeeting.project).selectinload(Project.departments),
        selectinload(ZoomMeeting.project).selectinload(Project.team_members),
        selectinload(ZoomMeeting.series).selectinload(MeetingSeries.audience),
        selectinload(ZoomMeeting.invitees), selectinload(ZoomMeeting.participants),
        selectinload(ZoomMeeting.agenda_items), selectinload(ZoomMeeting.transcript),
    )
    if not is_admin(current_user):
        invited = exists().where(ZoomMeetingInvitee.meeting_id == ZoomMeeting.id, ZoomMeetingInvitee.user_id == current_user.id)
        lead = exists().where(Project.id == ZoomMeeting.project_id, Project.lead_id == current_user.id)
        series_owner = exists().where(MeetingSeries.id == ZoomMeeting.series_id, MeetingSeries.created_by == current_user.id)
        stmt = stmt.where(or_(invited, ZoomMeeting.created_by == current_user.id, lead, series_owner))
    now = now_utc()
    if when == "upcoming":
        stmt = stmt.where(ZoomMeeting.status.in_(ACTIVE), ZoomMeeting.scheduled_start + func.make_interval(0, 0, 0, 0, 0, ZoomMeeting.duration_minutes) >= now)
        stmt = stmt.order_by(ZoomMeeting.scheduled_start.asc())
    elif when == "past":
        stmt = stmt.where(or_(ZoomMeeting.status.not_in(ACTIVE),
                              ZoomMeeting.scheduled_start + func.make_interval(0, 0, 0, 0, 0, ZoomMeeting.duration_minutes) < now))
        stmt = stmt.order_by(ZoomMeeting.scheduled_start.desc())
    else:
        stmt = stmt.order_by(ZoomMeeting.scheduled_start.desc())
    if project_id:
        stmt = stmt.where(ZoomMeeting.project_id == project_id)
    if series_id:
        stmt = stmt.where(ZoomMeeting.series_id == series_id)
    if kind == "project":
        stmt = stmt.where(ZoomMeeting.project_id.is_not(None))
    elif kind == "department":
        stmt = stmt.where(ZoomMeeting.series_id.is_not(None))
    if status:
        stmt = stmt.where(ZoomMeeting.status.in_([s for s in status.split(",") if s]))
    if date_from:
        stmt = stmt.where(ZoomMeeting.scheduled_start >= datetime.combine(date_from, datetime.min.time(), tzinfo=tzinfo(TZ_DEFAULT)))
    if date_to:
        stmt = stmt.where(ZoomMeeting.scheduled_start < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=tzinfo(TZ_DEFAULT)))
    if has_transcript is not None:
        t = exists().where(MeetingTranscript.meeting_id == ZoomMeeting.id)
        stmt = stmt.where(t if has_transcript else ~t)
    if q:
        for word in q.split()[:4]:
            stmt = stmt.where(ZoomMeeting.title.ilike(f"%{word}%"))
    rows = (await db.execute(stmt.limit(limit))).scalars().all()
    return [_summary(m, current_user) for m in rows]


# ---------------------------------------------------------------- project meetings
@router.post("/projects/{project_id}/meetings", status_code=201)
async def create_project_meeting(project_id: int, payload: MeetingCreate, background_tasks: BackgroundTasks,
                                 db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    project = (await db.execute(select(Project).options(
        selectinload(Project.team_members), selectinload(Project.stations), selectinload(Project.departments))
        .where(Project.id == project_id))).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not can_schedule_meeting(current_user, project):
        raise HTTPException(status_code=403, detail="You do not have permission to schedule meetings")
    if project.status in (ProjectStatus.DONE, ProjectStatus.ARCHIVED):
        raise HTTPException(status_code=400, detail="Cannot schedule meetings for completed or archived projects")
    start = payload.start_time.astimezone(timezone.utc)
    if start <= now_utc():
        raise HTTPException(status_code=400, detail="Start time must be in the future")
    invitees = await _active_user_ids(db, set(payload.invitee_ids))
    if not invitees:
        raise HTTPException(status_code=400, detail="Invite at least one person")
    if not zoom_configured():
        raise HTTPException(status_code=503, detail="Zoom is not set up on the server")
    host, block = await pick_zoom_host(db, start, payload.duration_minutes)
    if host is None:
        raise HTTPException(status_code=409, detail=clash_message(block, current_user, payload.timezone))
    try:
        z = await get_zoom_client().create_meeting(host, payload.title, start, payload.duration_minutes, payload.agenda, payload.recording_enabled)
    except ZoomError as e:
        raise _zoom_http_error(e)
    m = ZoomMeeting(project_id=project_id, title=payload.title.strip(), agenda=payload.agenda, scheduled_start=start,
                    duration_minutes=payload.duration_minutes, timezone=payload.timezone, recording_enabled=payload.recording_enabled,
                    zoom_meeting_id=z["id"], zoom_meeting_uuid=z["uuid"], zoom_host_email=host, join_url=z["join_url"],
                    created_by=current_user.id, meeting_type="zoom",
                    check_after=start + timedelta(minutes=payload.duration_minutes + 60))
    db.add(m)
    try:
        await db.flush()
        for uid in invitees:
            db.add(ZoomMeetingInvitee(meeting_id=m.id, user_id=uid, source="manual"))
        await log_activity(db, actor_id=current_user.id, action="meeting_scheduled", entity_type="project", entity_id=project_id,
                           detail=f"Meeting: {m.title}")
        await db.commit()
    except Exception:
        try:
            await get_zoom_client().delete_meeting(z["id"])
        except Exception:
            pass
        raise
    background_tasks.add_task(notify.invited, m.id, list(invitees))
    m = await load_meeting(db, m.id)
    return _summary(m, current_user)


@router.get("/projects/{project_id}/meetings")
async def list_project_meetings(project_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    project = (await db.execute(select(Project).options(selectinload(Project.team_members), selectinload(Project.stations),
                                                        selectinload(Project.departments)).where(Project.id == project_id))).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not can_view_project(current_user, project):
        raise HTTPException(status_code=403, detail="You do not have permission to view this project")
    rows = (await db.execute(select(ZoomMeeting).options(*meeting_options())
                             .where(ZoomMeeting.project_id == project_id).order_by(ZoomMeeting.scheduled_start))).scalars().all()
    return [_summary(m, current_user) for m in rows if can_view_meeting(current_user, m)]


# ---------------------------------------------------------------- department meetings (series)
def _validate_pairs_exist(pairs: set[tuple[int, int]], stations: list[Station]):
    by_id = {s.id: {d.id for d in s.departments} for s in stations}
    for st, dp in pairs:
        if st not in by_id or dp not in by_id[st]:
            raise HTTPException(status_code=400, detail="One of the chosen departments is not at the chosen station")


async def _load_stations(db: AsyncSession, ids) -> list[Station]:
    if not ids:
        return []
    return (await db.execute(select(Station).options(selectinload(Station.departments)).where(Station.id.in_(list(ids))))).scalars().all()


@router.post("/series/preview-audience")
async def preview_audience(payload: AudiencePreview, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    pairs = {(p.station_id, p.department_id) for p in payload.pairs}
    ids = await audience_user_ids(db, pairs, set(payload.add_user_ids), set(payload.remove_user_ids))
    names = (await db.execute(select(User.name).where(User.id.in_(list(ids))).order_by(User.name).limit(8))).scalars().all() if ids else []
    return {"count": len(ids), "sample": names}


async def _series_or_404(db: AsyncSession, series_id: int) -> MeetingSeries:
    s = (await db.execute(select(MeetingSeries).options(
        selectinload(MeetingSeries.audience), selectinload(MeetingSeries.people).selectinload(MeetingSeriesPerson.user),
        selectinload(MeetingSeries.creator)).where(MeetingSeries.id == series_id))).scalar_one_or_none()
    if not s:
        raise HTTPException(status_code=404, detail="Meeting series not found")
    return s


def _can_manage_series(user: User, s: MeetingSeries) -> bool:
    return is_admin(user) or s.created_by == user.id or can_manage_department_pairs(user, series_pairs(s))


@router.post("/series", status_code=201)
async def create_series(payload: SeriesCreate, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    pairs = {(p.station_id, p.department_id) for p in payload.pairs}
    if not pairs and not payload.add_user_ids:
        raise HTTPException(status_code=400, detail="Choose at least one department or person")
    if not can_manage_department_pairs(current_user, pairs):
        raise HTTPException(status_code=403, detail="You can create department meetings only for the departments you manage (needs the 'Manage meetings' permission)")
    _validate_pairs_exist(pairs, await _load_stations(db, {st for st, _ in pairs}))
    if payload.meeting_type == "physical" and not (payload.venue or "").strip():
        raise HTTPException(status_code=400, detail="Enter the venue for a physical meeting")
    if payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="The end date is before the start date")
    s = MeetingSeries(title=payload.title.strip(), agenda=payload.agenda, meeting_type=payload.meeting_type,
                      venue=(payload.venue or "").strip() or None, timezone=payload.timezone, repeat=payload.repeat,
                      start_date=payload.start_date, start_time=payload.start_time, duration_minutes=payload.duration_minutes,
                      end_date=payload.end_date if payload.repeat != "none" else payload.start_date,
                      recording_enabled=payload.recording_enabled, created_by=current_user.id)
    if local_start(s, payload.start_date) <= now_utc():
        raise HTTPException(status_code=400, detail="The first meeting must be in the future")
    if payload.meeting_type == "zoom" and not zoom_configured():
        raise HTTPException(status_code=503, detail="Zoom is not set up on the server; choose Physical or ask the administrator")
    # a one-off Zoom meeting that clashes is refused outright, like a project meeting
    if payload.meeting_type == "zoom" and payload.repeat == "none":
        host, block = await pick_zoom_host(db, local_start(s, payload.start_date), payload.duration_minutes)
        if host is None:
            raise HTTPException(status_code=409, detail=clash_message(block, current_user, payload.timezone))
    db.add(s)
    await db.flush()
    for st, dp in pairs:
        db.add(MeetingSeriesAudience(series_id=s.id, station_id=st, department_id=dp))
    for uid in await _active_user_ids(db, set(payload.add_user_ids)):
        db.add(MeetingSeriesPerson(series_id=s.id, user_id=uid, mode="add"))
    for uid in set(payload.remove_user_ids):
        db.add(MeetingSeriesPerson(series_id=s.id, user_id=uid, mode="remove"))
    await db.flush()
    s = await _series_or_404(db, s.id)
    try:
        made = await extend_series(db, s, current_user)
    except ZoomError as e:
        await db.rollback()
        raise _zoom_http_error(e)
    await log_activity(db, actor_id=current_user.id, action="meeting_series_created", entity_type="meeting_series", entity_id=s.id,
                       detail=f"{s.title} · {schedule_text(s)}")
    await db.commit()
    background_tasks.add_task(notify.series_invited, s.id)
    return {"id": s.id, "meetings_created": len(made),
            "clashes": [{"meeting_id": m.id, "date": _iso(m.scheduled_start), "note": m.clash_note} for m in made if m.clash_note]}


@router.get("/series/{series_id}")
async def get_series(series_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    s = await _series_or_404(db, series_id)
    manage = _can_manage_series(current_user, s)
    rows = (await db.execute(select(ZoomMeeting).options(
        selectinload(ZoomMeeting.invitees), selectinload(ZoomMeeting.participants), selectinload(ZoomMeeting.agenda_items),
        selectinload(ZoomMeeting.transcript), selectinload(ZoomMeeting.series).selectinload(MeetingSeries.audience),
        selectinload(ZoomMeeting.project)).where(ZoomMeeting.series_id == s.id).order_by(ZoomMeeting.scheduled_start.desc()))).scalars().all()
    visible = [m for m in rows if manage or can_view_meeting(current_user, m)]
    if not visible and not manage:
        raise HTTPException(status_code=403, detail="You were not invited to this meeting")
    stations = await _load_stations(db, {a.station_id for a in s.audience})
    st_by = {x.id: x for x in stations}
    audience = []
    for a in s.audience:
        st = st_by.get(a.station_id)
        dname = next((d.name for d in (st.departments if st else []) if d.id == a.department_id), "?")
        audience.append({"station_id": a.station_id, "department_id": a.department_id, "station": (st.code or st.name) if st else "?", "department": dname})
    return {
        "id": s.id, "title": s.title, "agenda": s.agenda, "meeting_type": s.meeting_type, "venue": s.venue, "timezone": s.timezone,
        "repeat": s.repeat, "start_date": _iso(s.start_date), "start_time": s.start_time, "duration_minutes": s.duration_minutes,
        "end_date": _iso(s.end_date), "recording_enabled": s.recording_enabled, "is_active": s.is_active,
        "schedule": schedule_text(s), "organiser": _person(s.creator), "audience": audience,
        "people": [{"user_id": p.user_id, "mode": p.mode, "name": p.user.name if p.user else "?"} for p in s.people],
        "can_manage": manage, "meetings": [_summary(m, current_user) for m in visible],
    }


@router.patch("/series/{series_id}")
async def update_series(series_id: int, payload: SeriesUpdate, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    """Changes apply to every future date that hasn't started. Past meetings never change."""
    s = await _series_or_404(db, series_id)
    if not _can_manage_series(current_user, s):
        raise HTTPException(status_code=403, detail="Only the organiser or Admin can change this repeating meeting")
    if not s.is_active:
        raise HTTPException(status_code=400, detail="This repeating meeting has ended")
    changes: list[str] = []
    if payload.pairs is not None:
        pairs = {(p.station_id, p.department_id) for p in payload.pairs}
        if not can_manage_department_pairs(current_user, pairs):
            raise HTTPException(status_code=403, detail="You can only choose departments you manage")
        _validate_pairs_exist(pairs, await _load_stations(db, {st for st, _ in pairs}))
        for a in list(s.audience):
            await db.delete(a)
        await db.flush()
        for st, dp in pairs:
            db.add(MeetingSeriesAudience(series_id=s.id, station_id=st, department_id=dp))
        changes.append("Invited departments changed")
    if payload.add_user_ids is not None or payload.remove_user_ids is not None:
        for p in list(s.people):
            await db.delete(p)
        await db.flush()
        for uid in await _active_user_ids(db, set(payload.add_user_ids or [])):
            db.add(MeetingSeriesPerson(series_id=s.id, user_id=uid, mode="add"))
        for uid in set(payload.remove_user_ids or []):
            db.add(MeetingSeriesPerson(series_id=s.id, user_id=uid, mode="remove"))
    for field in ("title", "agenda", "venue", "recording_enabled"):
        v = getattr(payload, field)
        if v is not None and v != getattr(s, field):
            setattr(s, field, v.strip() if isinstance(v, str) else v)
            changes.append({"title": "Title", "agenda": "Agenda", "venue": "Venue", "recording_enabled": "Recording"}[field] + " changed")
    time_changed = False
    if payload.start_time and payload.start_time != s.start_time:
        s.start_time, time_changed = payload.start_time, True
        changes.append(f"Time changed to {payload.start_time}")
    if payload.duration_minutes and payload.duration_minutes != s.duration_minutes:
        s.duration_minutes, time_changed = payload.duration_minutes, True
        changes.append(f"Duration changed to {payload.duration_minutes} minutes")
    if payload.clear_end_date:
        s.end_date = None
        changes.append("No end date")
    elif payload.end_date:
        s.end_date = payload.end_date
        changes.append(f"Ends on {payload.end_date:%d %b %Y}")
    await db.flush()
    s = await _series_or_404(db, s.id)
    future = (await db.execute(select(ZoomMeeting).options(selectinload(ZoomMeeting.invitees), selectinload(ZoomMeeting.series).selectinload(MeetingSeries.audience))
                               .where(ZoomMeeting.series_id == s.id, ZoomMeeting.status == ZoomMeetingStatus.SCHEDULED.value,
                                      ZoomMeeting.scheduled_start > now_utc()))).scalars().all()
    clashes = []
    for m in future:
        d = m.scheduled_start.astimezone(tzinfo(s.timezone)).date()
        if s.end_date and d > s.end_date:  # dates after a new end date go away
            if m.zoom_meeting_id:
                try:
                    await get_zoom_client().delete_meeting(m.zoom_meeting_id)
                except ZoomError:
                    pass
            m.status, m.cancelled_at, m.check_after = ZoomMeetingStatus.CANCELLED.value, now_utc(), None
            continue
        m.title, m.agenda, m.venue, m.recording_enabled = s.title, s.agenda, s.venue, s.recording_enabled
        if time_changed:
            m.scheduled_start, m.duration_minutes = local_start(s, d), s.duration_minutes
            m.check_after = end_of(m) + timedelta(minutes=60)
            m.reminder_day_sent_at = m.reminder_soon_sent_at = None
        m.updated_at = now_utc()
        await refresh_series_invitees(db, m, s)
        if m.meeting_type == "zoom":
            try:
                if m.zoom_meeting_id and time_changed:
                    host, block = await pick_zoom_host(db, m.scheduled_start, m.duration_minutes, exclude_id=m.id)
                    if host is None:  # the new time clashes: this date loses its Zoom link until moved
                        await get_zoom_client().delete_meeting(m.zoom_meeting_id)
                        m.zoom_meeting_id = m.zoom_meeting_uuid = m.join_url = None
                        m.clash_note = clash_message(block, current_user, s.timezone)
                    else:
                        await get_zoom_client().update_meeting(m.zoom_meeting_id, m.title, m.scheduled_start, m.duration_minutes, m.agenda, m.recording_enabled)
                elif m.zoom_meeting_id:
                    await get_zoom_client().update_meeting(m.zoom_meeting_id, m.title, m.scheduled_start, m.duration_minutes, m.agenda, m.recording_enabled)
                else:
                    await create_zoom_for(db, m, current_user)
            except ZoomError as e:
                m.clash_note = f"Zoom could not update this date: {e.message[:200]}"
            if m.clash_note:
                clashes.append({"meeting_id": m.id, "date": _iso(m.scheduled_start), "note": m.clash_note})
        await db.flush()
    await extend_series(db, s, current_user)
    await log_activity(db, actor_id=current_user.id, action="meeting_series_updated", entity_type="meeting_series", entity_id=s.id,
                       detail="; ".join(changes) or "updated")
    await db.commit()
    if changes:
        people = await series_people(db, s)
        background_tasks.add_task(notify.series_changed, s.id, "; ".join(changes) + ". The new details apply from the next meeting.", list(people))
    return {"ok": True, "changes": changes, "clashes": clashes}


@router.post("/series/{series_id}/end")
async def end_series(series_id: int, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
                     current_user: User = Depends(get_current_user)):
    s = await _series_or_404(db, series_id)
    if not _can_manage_series(current_user, s):
        raise HTTPException(status_code=403, detail="Only the organiser or Admin can end this repeating meeting")
    future = (await db.execute(select(ZoomMeeting).options(selectinload(ZoomMeeting.invitees)).where(
        ZoomMeeting.series_id == s.id, ZoomMeeting.status == ZoomMeetingStatus.SCHEDULED.value, ZoomMeeting.scheduled_start > now_utc()))).scalars().all()
    people = {i.user_id for m in future for i in m.invitees}
    for m in future:
        if m.zoom_meeting_id:
            try:
                await get_zoom_client().delete_meeting(m.zoom_meeting_id)
            except ZoomError:
                pass
        m.status, m.cancelled_at, m.check_after = ZoomMeetingStatus.CANCELLED.value, now_utc(), None
    s.is_active = False
    s.end_date = datetime.now(tzinfo(s.timezone)).date()
    await log_activity(db, actor_id=current_user.id, action="meeting_series_ended", entity_type="meeting_series", entity_id=s.id, detail=s.title)
    await db.commit()
    background_tasks.add_task(notify.series_changed, s.id, "This repeating meeting has ended. Future dates are cancelled.", list(people))
    return {"ok": True, "cancelled": len(future)}


# ---------------------------------------------------------------- one meeting
@router.get("/recordings/{recording_id}/download")
async def download_recording(recording_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    rec = (await db.execute(select(ZoomMeetingRecording).where(ZoomMeetingRecording.id == recording_id))).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Recording not found")
    m = await _get_meeting_or_404(db, rec.meeting_id, current_user)
    if m.recording_expires_at and m.recording_expires_at < now_utc():
        raise HTTPException(status_code=410, detail="Zoom has deleted this recording. The transcript is kept in the PMS.")
    if not rec.download_url:
        raise HTTPException(status_code=400, detail="Download link not available")
    try:
        stream = await get_zoom_client().stream_recording(rec.download_url)
    except ZoomError as e:
        if e.status_code == 404:
            raise HTTPException(status_code=410, detail="Zoom no longer has this recording. The transcript is kept in the PMS.")
        raise _zoom_http_error(e)
    return StreamingResponse(stream, media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="meeting_{m.id}_{rec.id}.{(rec.file_type or "mp4").lower()}"'})


@router.patch("/actions/{action_id}")
async def update_action(action_id: int, payload: ActionUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    a = (await db.execute(select(MeetingAction).where(MeetingAction.id == action_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Action item not found")
    m = await _get_meeting_or_404(db, a.meeting_id, current_user)
    manage = can_manage_meeting(current_user, m)
    owner_only = a.owner_id == current_user.id and not manage
    if not manage and not owner_only:
        raise HTTPException(status_code=403, detail="Only the organiser or the person responsible can change this action")
    if owner_only and (payload.text or payload.owner_id or payload.due_date or payload.task_id):
        raise HTTPException(status_code=403, detail="You can only mark your own action as done or open")
    if payload.text is not None:
        a.text = payload.text.strip()
    if payload.owner_id is not None:
        a.owner_id = payload.owner_id or None
    if payload.clear_due_date:
        a.due_date = None
    elif payload.due_date is not None:
        a.due_date = payload.due_date
    if payload.status:
        a.status = payload.status
        a.done_at = now_utc() if payload.status == "Done" else None
    if payload.task_id is not None:
        a.task_id = payload.task_id or None
    await db.commit()
    a = (await db.execute(select(MeetingAction).options(selectinload(MeetingAction.owner), selectinload(MeetingAction.task))
                          .where(MeetingAction.id == action_id))).scalar_one()
    return _action_out(a)


@router.delete("/actions/{action_id}")
async def delete_action(action_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    a = (await db.execute(select(MeetingAction).where(MeetingAction.id == action_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Action item not found")
    await _get_meeting_or_404(db, a.meeting_id, current_user, manage=True)
    await db.delete(a)
    await db.commit()
    return {"ok": True}


@router.get("/{meeting_id}")
async def get_meeting(meeting_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user)
    return await _detail(db, m, current_user)


@router.patch("/{meeting_id}")
async def update_meeting(meeting_id: int, payload: MeetingUpdate, background_tasks: BackgroundTasks,
                         db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if m.status != ZoomMeetingStatus.SCHEDULED.value or m.scheduled_start <= now_utc():
        raise HTTPException(status_code=400, detail="Only meetings that haven't started can be edited")
    tz = tzinfo(m.timezone)
    changes: list[str] = []
    new_start = payload.start_time.astimezone(timezone.utc) if payload.start_time else m.scheduled_start
    new_dur = payload.duration_minutes or m.duration_minutes
    if payload.start_time and new_start <= now_utc():
        raise HTTPException(status_code=400, detail="Start time must be in the future")
    time_changed = new_start != m.scheduled_start or new_dur != m.duration_minutes
    if new_start != m.scheduled_start:
        changes.append(f"Time: {m.scheduled_start.astimezone(tz):%a %d %b %H:%M} → {new_start.astimezone(tz):%a %d %b %H:%M}")
    if new_dur != m.duration_minutes:
        changes.append(f"Duration: {m.duration_minutes} → {new_dur} minutes")
    if payload.title and payload.title.strip() != m.title:
        changes.append(f"Title: {payload.title.strip()}")
    if payload.agenda is not None and payload.agenda != (m.agenda or ""):
        changes.append("Agenda updated")
    if payload.venue is not None and m.meeting_type == "physical" and payload.venue.strip() != (m.venue or ""):
        changes.append(f"Venue: {payload.venue.strip()}")
    if m.meeting_type == "zoom" and time_changed:
        host, block = await pick_zoom_host(db, new_start, new_dur, exclude_id=m.id)
        if host is None:
            raise HTTPException(status_code=409, detail=clash_message(block, current_user, m.timezone))
        if m.zoom_meeting_id and host != m.zoom_host_email and m.zoom_host_email:
            # its own host is busy at the new time but another account is free: move it there
            try:
                await get_zoom_client().delete_meeting(m.zoom_meeting_id)
            except ZoomError:
                pass
            m.zoom_meeting_id = m.zoom_meeting_uuid = m.join_url = None
    m.title = payload.title.strip() if payload.title else m.title
    if payload.agenda is not None:
        m.agenda = payload.agenda
    if payload.venue is not None and m.meeting_type == "physical":
        m.venue = payload.venue.strip() or m.venue
    if payload.recording_enabled is not None:
        m.recording_enabled = payload.recording_enabled
    m.scheduled_start, m.duration_minutes = new_start, new_dur
    if time_changed:
        m.check_after = end_of(m) + timedelta(minutes=60)
        m.reminder_day_sent_at = m.reminder_soon_sent_at = None
    m.updated_at = now_utc()
    if m.meeting_type == "zoom":
        try:
            if m.zoom_meeting_id:
                await get_zoom_client().update_meeting(m.zoom_meeting_id, m.title, m.scheduled_start, m.duration_minutes, m.agenda, m.recording_enabled)
            else:
                note = await create_zoom_for(db, m, current_user)
                if note:
                    raise HTTPException(status_code=409, detail=note)
        except ZoomError as e:
            await db.rollback()
            raise _zoom_http_error(e)
    added, removed_ids = [], []
    if payload.invitee_ids is not None:
        want = await _active_user_ids(db, set(payload.invitee_ids))
        if not want:
            raise HTTPException(status_code=400, detail="Invite at least one person")
        have = {i.user_id: i for i in m.invitees}
        for uid, inv in have.items():
            if uid not in want:
                removed_ids.append(uid)
                await db.delete(inv)
        for uid in want - set(have):
            added.append(uid)
            db.add(ZoomMeetingInvitee(meeting_id=m.id, user_id=uid, source="manual"))
        if added or removed_ids:
            changes.append(f"People: {len(added)} added, {len(removed_ids)} removed")
    entity = ("project", m.project_id) if m.project_id else ("meeting_series", m.series_id)
    await log_activity(db, actor_id=current_user.id, action="meeting_updated", entity_type=entity[0], entity_id=entity[1],
                       detail=f"{m.title}: " + ("; ".join(changes) or "no changes"))
    await db.commit()
    stay = [i.user_id for i in (await load_meeting(db, m.id)).invitees if i.user_id not in added and i.user_id != m.created_by]
    detail_changes = [c for c in changes if not c.startswith("People:")]
    if detail_changes and stay:
        background_tasks.add_task(notify.updated, m.id, stay, detail_changes)
    if added:
        background_tasks.add_task(notify.invited, m.id, added)
    if removed_ids:
        background_tasks.add_task(notify.removed, m.id, removed_ids)
    m = await load_meeting(db, m.id)
    return await _detail(db, m, current_user)


@router.delete("/{meeting_id}")
async def cancel_meeting(meeting_id: int, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if m.status != ZoomMeetingStatus.SCHEDULED.value:
        raise HTTPException(status_code=400, detail="Only scheduled meetings can be cancelled")
    if m.zoom_meeting_id:
        try:
            await get_zoom_client().delete_meeting(m.zoom_meeting_id)
        except ZoomError as e:
            if e.status_code != 503:
                raise _zoom_http_error(e)
    m.status, m.cancelled_at, m.check_after = ZoomMeetingStatus.CANCELLED.value, now_utc(), None
    entity = ("project", m.project_id) if m.project_id else ("meeting_series", m.series_id)
    await log_activity(db, actor_id=current_user.id, action="meeting_cancelled", entity_type=entity[0], entity_id=entity[1], detail=f"Meeting: {m.title}")
    await db.commit()
    background_tasks.add_task(notify.cancelled, m.id)
    return {"message": "Meeting cancelled"}


@router.post("/{meeting_id}/sync")
async def sync_meeting(meeting_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Refresh attendance, recordings and the transcript from Zoom now."""
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if m.meeting_type != "zoom" or not m.zoom_meeting_id:
        raise HTTPException(status_code=400, detail="This meeting has no Zoom meeting to refresh from")
    got = await sync_participants(db, m)
    await fetch_recordings(db, m)
    await db.commit()
    m = await load_meeting(db, m.id)
    out = await _detail(db, m, current_user)
    out["refreshed"] = got
    return out


@router.put("/{meeting_id}/agenda")
async def save_agenda(meeting_id: int, items: list[AgendaItemIn], db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Replace the agenda points (and their minutes) in the given order."""
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if len(items) > 60:
        raise HTTPException(status_code=400, detail="At most 60 agenda points")
    existing = {a.id: a for a in m.agenda_items}
    keep = set()
    for pos, it in enumerate(items):
        a = existing.get(it.id) if it.id else None
        if a is None:
            a = MeetingAgendaItem(meeting_id=m.id)
            db.add(a)
        else:
            keep.add(a.id)
        a.position, a.title, a.presenter_id, a.minutes_allotted = pos, it.title.strip(), it.presenter_id or None, it.minutes_allotted
        a.discussion, a.decisions = (it.discussion or "").strip() or None, (it.decisions or "").strip() or None
    for aid, a in existing.items():
        if aid not in keep:
            await db.delete(a)
    m.updated_at = now_utc()
    await db.commit()
    m = await load_meeting(db, m.id)
    return await _detail(db, m, current_user)


@router.post("/{meeting_id}/actions", status_code=201)
async def add_action(meeting_id: int, payload: ActionIn, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    a = MeetingAction(meeting_id=m.id, text=payload.text.strip(), owner_id=payload.owner_id or None, due_date=payload.due_date,
                      created_by=current_user.id)
    db.add(a)
    await db.commit()
    a = (await db.execute(select(MeetingAction).options(selectinload(MeetingAction.owner), selectinload(MeetingAction.task))
                          .where(MeetingAction.id == a.id))).scalar_one()
    return _action_out(a)


@router.put("/{meeting_id}/attendance")
async def save_attendance(meeting_id: int, rows: list[AttendanceIn], db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Physical meetings: the organiser ticks Present / Absent / Late / Excused."""
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if m.meeting_type != "physical":
        raise HTTPException(status_code=400, detail="Zoom meetings record attendance automatically")
    if m.scheduled_start > now_utc() + timedelta(minutes=30):
        raise HTTPException(status_code=400, detail="Attendance can be taken from 30 minutes before the start")
    by = {i.user_id: i for i in m.invitees}
    for r in rows:
        if r.user_id in by:
            by[r.user_id].attendance = r.attendance
    if any(r.attendance in ("Present", "Late") for r in rows) and m.status in ACTIVE and end_of(m) <= now_utc():
        m.status, m.check_after = ZoomMeetingStatus.ENDED.value, None
    await db.commit()
    m = await load_meeting(db, m.id)
    return await _detail(db, m, current_user)


@router.post("/{meeting_id}/held")
async def set_held(meeting_id: int, payload: HeldIn, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Physical meetings: mark as held or not held once the start time has passed."""
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if m.meeting_type != "physical":
        raise HTTPException(status_code=400, detail="Zoom meetings are checked with Zoom automatically")
    if m.status == ZoomMeetingStatus.CANCELLED.value or m.scheduled_start > now_utc():
        raise HTTPException(status_code=400, detail="This can be set after the meeting time has started")
    m.status = ZoomMeetingStatus.ENDED.value if payload.held else ZoomMeetingStatus.NOT_HELD.value
    m.check_after = None
    await db.commit()
    m = await load_meeting(db, m.id)
    return await _detail(db, m, current_user)


@router.post("/{meeting_id}/publish-minutes")
async def publish_minutes(meeting_id: int, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    if not any((a.discussion or a.decisions) for a in m.agenda_items) and not m.actions:
        raise HTTPException(status_code=400, detail="Write some minutes or action items first")
    m.minutes_published_at, m.minutes_published_by = now_utc(), current_user.id
    await db.commit()
    background_tasks.add_task(notify.minutes, m.id)
    m = await load_meeting(db, m.id)
    return await _detail(db, m, current_user)


@router.post("/{meeting_id}/link-project")
async def link_project(meeting_id: int, payload: LinkProjectIn, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user, manage=True)
    p = (await db.execute(select(Project).where(Project.id == payload.project_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    m.linked_project_id = p.id
    await db.commit()
    return {"ok": True}


@router.get("/{meeting_id}/transcript.txt", response_class=PlainTextResponse)
async def transcript_text(meeting_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    m = await _get_meeting_or_404(db, meeting_id, current_user)
    if not m.transcript:
        raise HTTPException(status_code=404, detail="No transcript yet")
    lines = [f"{m.title} — {m.scheduled_start.astimezone(tzinfo(m.timezone)):%a %d %b %Y %H:%M}", ""]
    for e in m.transcript.entries or []:
        t = int(e.get("start") or 0)
        lines.append(f"[{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}] {e.get('speaker') or 'Speaker'}: {e.get('text')}")
    return PlainTextResponse("\n".join(lines), headers={"Content-Disposition": f'attachment; filename="transcript_meeting_{m.id}.txt"'})
