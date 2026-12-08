"""
Meeting emails: invitation, update, removal, cancellation, reminders, minutes.
Times are shown in the meeting's own time zone (e.g. Asia/Karachi), never UTC.
"""
import html
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import settings

OFFICIAL_NOTE = ("Please join with your official RLK Zoom account (the same email as your PMS login). "
                 "Zoom will not let in personal accounts, and your attendance is recorded from it.")


def esc(s) -> str:
    return html.escape(str(s or ""))


def local(dt: datetime | None, tz: str | None) -> datetime | None:
    if dt is None:
        return None
    try:
        return dt.astimezone(ZoneInfo(tz or "Asia/Karachi"))
    except Exception:
        return dt


def when_text(meeting) -> str:
    d = local(meeting.scheduled_start, meeting.timezone)
    if not d:
        return "TBD"
    return d.strftime("%a %d %b %Y, %I:%M %p").replace(" 0", " ")


def link(meeting) -> str:
    if hasattr(meeting, "repeat"):  # a series, not one meeting
        return f"{settings.FRONTEND_URL}/meetings/series/{meeting.id}"
    return f"{settings.FRONTEND_URL}/meetings/{meeting.id}"


def _place_lines(meeting) -> list[str]:
    if meeting.meeting_type == "physical":
        return [f"Where: {esc(meeting.venue or 'to be announced')}"]
    return ["Where: Zoom (link below)"]


def _layout(heading: str, intro: str, meeting, lines: list[str], show_join: bool = True, extra_html: str = "") -> str:
    rows = "".join(f"<p style='margin:4px 0 0;font-size:13px;color:#475569'>{l}</p>" for l in lines)
    join = ""
    if show_join and meeting.meeting_type != "physical" and meeting.join_url:
        join = (f'<a href="{esc(meeting.join_url)}" style="display:inline-block;background:#C9A24B;color:#15171C;'
                f'padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:700;font-size:14px;margin-right:8px">Join Zoom meeting</a>')
    note = ""
    if show_join and meeting.meeting_type != "physical":
        note = f"<p style='font-size:12px;color:#8a6a1f;background:#fbf4e2;border-radius:8px;padding:10px;margin-top:14px'>{esc(OFFICIAL_NOTE)}</p>"
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:520px;margin:0 auto;color:#15171C">
      <h2 style="margin:0 0 6px">{esc(heading)}</h2>
      <p style="font-size:14px;color:#334155;margin:0 0 14px">{intro}</p>
      <div style="background:#f8fafc;border-radius:10px;padding:14px 16px">
        <p style="margin:0;font-weight:700">{esc(meeting.title)}</p>
        {rows}
      </div>
      {extra_html}
      <div style="margin-top:16px">{join}<a href="{link(meeting)}" style="display:inline-block;background:#15171C;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none;font-size:14px">Open in PMS</a></div>
      {note}
    </div>"""


def _base_lines(meeting) -> list[str]:
    lines = [f"When: {esc(when_text(meeting))} ({esc(meeting.timezone)})", f"Duration: {meeting.duration_minutes} minutes"]
    lines += _place_lines(meeting)
    if getattr(meeting, "project", None) is not None:
        lines.append(f"Project: {esc(meeting.project.name)}")
    if meeting.agenda:
        lines.append(f"Agenda: {esc(meeting.agenda)}")
    return lines


def invited(meeting, organiser: str) -> tuple[str, str]:
    return (f"Meeting invitation: {meeting.title}",
            _layout("You're invited to a meeting", f"{esc(organiser)} invited you.", meeting, _base_lines(meeting)))


def updated(meeting, changes: list[str]) -> tuple[str, str]:
    ch = "".join(f"<li>{esc(c)}</li>" for c in changes)
    extra = f"<p style='font-size:13px;margin:14px 0 4px;font-weight:600'>What changed</p><ul style='font-size:13px;margin:0'>{ch}</ul>"
    return (f"Meeting updated: {meeting.title}",
            _layout("A meeting was changed", "The details below are now current. The join link is unchanged.", meeting, _base_lines(meeting), extra_html=extra))


def removed(meeting) -> tuple[str, str]:
    return (f"Removed from meeting: {meeting.title}",
            _layout("You were removed from a meeting", "You no longer need to attend this meeting.", meeting,
                    [f"When: {esc(when_text(meeting))}"], show_join=False))


def cancelled(meeting) -> tuple[str, str]:
    return (f"Meeting cancelled: {meeting.title}",
            _layout("Meeting cancelled", f"The meeting on {esc(when_text(meeting))} has been cancelled.", meeting, [], show_join=False))


def reminder(meeting, soon: bool) -> tuple[str, str]:
    if soon:
        return (f"Starts in 15 minutes: {meeting.title}",
                _layout("Your meeting starts in 15 minutes", "You can join from 5 minutes before the start.", meeting, _base_lines(meeting)))
    return (f"Reminder: {meeting.title} tomorrow",
            _layout("Meeting reminder", "This meeting is in about 24 hours.", meeting, _base_lines(meeting)))


def series_invited(series, next_meeting, organiser: str, schedule_text: str) -> tuple[str, str]:
    lines = [f"Repeats: {esc(schedule_text)}", f"Next: {esc(when_text(next_meeting))}" if next_meeting else "No dates yet",
             f"Duration: {series.duration_minutes} minutes"]
    lines += _place_lines(next_meeting or series)
    meeting_like = next_meeting or series
    body = _layout("You're invited to a repeating meeting",
                   f"{esc(organiser)} added you. You'll get a reminder before each meeting.", meeting_like, lines,
                   show_join=bool(next_meeting))
    return f"Repeating meeting: {series.title}", body


def series_changed(series, text: str, next_meeting) -> tuple[str, str]:
    meeting_like = next_meeting or series
    return (f"Repeating meeting changed: {series.title}",
            _layout("A repeating meeting was changed", esc(text), meeting_like,
                    [f"Next: {esc(when_text(next_meeting))}"] if next_meeting else [], show_join=False))


def minutes_published(meeting, decisions: list[str], actions: list[tuple[str, str, str]]) -> tuple[str, str]:
    dec = "".join(f"<li>{esc(d)}</li>" for d in decisions) or "<li>No decisions recorded</li>"
    act = "".join(f"<li>{esc(t)} — {esc(o)}{(' · by ' + esc(d)) if d else ''}</li>" for t, o, d in actions) or "<li>No action items</li>"
    extra = (f"<p style='font-size:13px;margin:14px 0 4px;font-weight:600'>Decisions</p><ul style='font-size:13px;margin:0'>{dec}</ul>"
             f"<p style='font-size:13px;margin:14px 0 4px;font-weight:600'>Action items</p><ul style='font-size:13px;margin:0'>{act}</ul>")
    return (f"Minutes: {meeting.title} ({when_text(meeting)})",
            _layout("Meeting minutes", "The minutes of this meeting have been published.", meeting,
                    [f"When: {esc(when_text(meeting))}"], show_join=False, extra_html=extra))
