"""
Zoom meeting models for tracking project meetings, invitees, participants, and recordings.
"""
import enum

from sqlalchemy import Column, Integer, String, DateTime, Date, BigInteger, ForeignKey, Boolean, Text, JSON, func, UniqueConstraint
from sqlalchemy.orm import relationship

from app.database import Base


class ZoomMeetingStatus(str, enum.Enum):
    SCHEDULED = "Scheduled"
    STARTED = "Started"
    ENDED = "Ended"          # shown as "Held"
    CANCELLED = "Cancelled"
    NOT_HELD = "Not held"    # time passed and nobody joined (Zoom) / organiser marked it (physical)


class MeetingType(str, enum.Enum):
    ZOOM = "zoom"
    PHYSICAL = "physical"


class ZoomMeeting(Base):
    __tablename__ = "zoom_meetings"

    id = Column(Integer, primary_key=True, index=True)
    # A project meeting has project_id; a department meeting has series_id instead (one-off = series of one)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    series_id = Column(Integer, ForeignKey("meeting_series.id", ondelete="CASCADE"), nullable=True, index=True)
    meeting_type = Column(String(20), nullable=False, default=MeetingType.ZOOM.value, server_default="zoom")
    venue = Column(String(200), nullable=True)
    title = Column(String, nullable=False)
    agenda = Column(String, nullable=True)
    scheduled_start = Column(DateTime(timezone=True), nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    timezone = Column(String, nullable=False)
    status = Column(String, default=ZoomMeetingStatus.SCHEDULED.value, nullable=False)
    recording_enabled = Column(Boolean, default=True, nullable=False)
    zoom_meeting_id = Column(BigInteger, nullable=True, index=True)
    zoom_meeting_uuid = Column(String, nullable=True)
    zoom_host_email = Column(String, nullable=True)
    join_url = Column(String, nullable=True)
    actual_start = Column(DateTime(timezone=True), nullable=True)
    actual_end = Column(DateTime(timezone=True), nullable=True)
    actual_duration_minutes = Column(Integer, nullable=True)
    participants_synced_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=True)
    # Background work, kept in the database so a restart loses nothing
    check_after = Column(DateTime(timezone=True), nullable=True, index=True)   # ask Zoom "did it happen?" after this
    check_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    reminder_day_sent_at = Column(DateTime(timezone=True), nullable=True)
    reminder_soon_sent_at = Column(DateTime(timezone=True), nullable=True)
    recording_expires_at = Column(DateTime(timezone=True), nullable=True)
    clash_note = Column(String(300), nullable=True)   # a series date that could not get Zoom (busy)
    minutes_published_at = Column(DateTime(timezone=True), nullable=True)
    minutes_published_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    linked_project_id = Column(Integer, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)

    # Relationships
    project = relationship("Project", back_populates="zoom_meetings", foreign_keys=[project_id])
    series = relationship("MeetingSeries", back_populates="meetings")
    linked_project = relationship("Project", foreign_keys=[linked_project_id])
    agenda_items = relationship("MeetingAgendaItem", back_populates="meeting", cascade="all, delete-orphan",
                                order_by="MeetingAgendaItem.position")
    actions = relationship("MeetingAction", back_populates="meeting", cascade="all, delete-orphan",
                           order_by="MeetingAction.id", foreign_keys="MeetingAction.meeting_id")
    transcript = relationship("MeetingTranscript", back_populates="meeting", uselist=False, cascade="all, delete-orphan")
    creator = relationship("User", foreign_keys=[created_by])
    invitees = relationship("ZoomMeetingInvitee", back_populates="meeting", cascade="all, delete-orphan")
    participants = relationship("ZoomMeetingParticipant", back_populates="meeting", cascade="all, delete-orphan")
    recordings = relationship("ZoomMeetingRecording", back_populates="meeting", cascade="all, delete-orphan")


class ZoomMeetingInvitee(Base):
    __tablename__ = "zoom_meeting_invitees"

    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # "series" = came from the series' departments (refreshed for future dates); "manual" = added by hand
    source = Column(String(10), nullable=False, default="manual", server_default="manual")
    # physical meetings: Present / Absent / Late / Excused, ticked by the organiser
    attendance = Column(String(10), nullable=True)

    # Relationships
    meeting = relationship("ZoomMeeting", back_populates="invitees")
    user = relationship("User")


class ZoomMeetingParticipant(Base):
    __tablename__ = "zoom_meeting_participants"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name = Column(String, nullable=True)
    email = Column(String, nullable=True)
    join_time = Column(DateTime(timezone=True), nullable=True)
    leave_time = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, nullable=True)

    # Relationships
    meeting = relationship("ZoomMeeting", back_populates="participants")
    user = relationship("User")


class ZoomMeetingRecording(Base):
    __tablename__ = "zoom_meeting_recordings"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), nullable=False)
    zoom_file_id = Column(String, nullable=False)
    file_type = Column(String, nullable=True)
    recording_type = Column(String, nullable=True)
    file_size_bytes = Column(BigInteger, nullable=True)
    download_url = Column(String, nullable=True)
    play_url = Column(String, nullable=True)
    recording_start = Column(DateTime(timezone=True), nullable=True)
    recording_end = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    meeting = relationship("ZoomMeeting", back_populates="recordings")

    __table_args__ = (
        UniqueConstraint("meeting_id", "zoom_file_id", name="uq_meeting_zoom_file"),
    )


class MeetingSeries(Base):
    """A department meeting: one-off or repeating (weekly, every 2 weeks, monthly).
    Each date is a ZoomMeeting row with series_id set."""
    __tablename__ = "meeting_series"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    agenda = Column(Text, nullable=True)
    meeting_type = Column(String(20), nullable=False, default=MeetingType.ZOOM.value)
    venue = Column(String(200), nullable=True)
    timezone = Column(String(64), nullable=False, default="Asia/Karachi")
    repeat = Column(String(20), nullable=False, default="none")   # none | weekly | biweekly | monthly
    start_date = Column(Date, nullable=False)
    start_time = Column(String(5), nullable=False)                 # "HH:MM" local time
    duration_minutes = Column(Integer, nullable=False, default=60)
    end_date = Column(Date, nullable=True)
    recording_enabled = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    generated_until = Column(Date, nullable=True)                  # dates exist up to here

    creator = relationship("User", foreign_keys=[created_by])
    meetings = relationship("ZoomMeeting", back_populates="series", order_by="ZoomMeeting.scheduled_start")
    audience = relationship("MeetingSeriesAudience", back_populates="series", cascade="all, delete-orphan")
    people = relationship("MeetingSeriesPerson", back_populates="series", cascade="all, delete-orphan")


class MeetingSeriesAudience(Base):
    """'Department X at station Y is invited' (same station-aware pairs as projects)."""
    __tablename__ = "meeting_series_audience"

    series_id = Column(Integer, ForeignKey("meeting_series.id", ondelete="CASCADE"), primary_key=True)
    station_id = Column(Integer, ForeignKey("stations.id", ondelete="CASCADE"), primary_key=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True)

    series = relationship("MeetingSeries", back_populates="audience")


class MeetingSeriesPerson(Base):
    """People added to (add) or taken out of (remove) a series by hand."""
    __tablename__ = "meeting_series_people"

    series_id = Column(Integer, ForeignKey("meeting_series.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode = Column(String(10), nullable=False, default="add")       # add | remove

    series = relationship("MeetingSeries", back_populates="people")
    user = relationship("User")


class MeetingAgendaItem(Base):
    """One agenda point, with its minutes (discussion + decisions) filled in after the meeting."""
    __tablename__ = "meeting_agenda_items"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    title = Column(String(300), nullable=False)
    presenter_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    minutes_allotted = Column(Integer, nullable=True)
    discussion = Column(Text, nullable=True)
    decisions = Column(Text, nullable=True)

    meeting = relationship("ZoomMeeting", back_populates="agenda_items")
    presenter = relationship("User")


class MeetingAction(Base):
    """An action item: what, who, by when. May be turned into a task."""
    __tablename__ = "meeting_actions"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    text = Column(String(500), nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    due_date = Column(Date, nullable=True)
    status = Column(String(10), nullable=False, default="Open")    # Open | Done
    task_id = Column(Integer, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    done_at = Column(DateTime(timezone=True), nullable=True)

    meeting = relationship("ZoomMeeting", back_populates="actions", foreign_keys=[meeting_id])
    owner = relationship("User", foreign_keys=[owner_id])
    task = relationship("Task")


class MeetingTranscript(Base):
    """Zoom's transcript, kept in our database permanently (the video stays on Zoom)."""
    __tablename__ = "meeting_transcripts"

    meeting_id = Column(Integer, ForeignKey("zoom_meetings.id", ondelete="CASCADE"), primary_key=True)
    vtt = Column(Text, nullable=False)
    entries = Column(JSON, nullable=False, default=list)  # [{start, speaker, text}]
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())

    meeting = relationship("ZoomMeeting", back_populates="transcript")
