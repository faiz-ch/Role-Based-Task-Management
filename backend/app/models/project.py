"""
Project model. Projects can span multiple departments and have a team of members.
Projects contain tasks, which can have subtasks.
"""
import enum

from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, Enum, Table, func
from sqlalchemy.orm import relationship

from app.database import Base


class ProjectStatus(str, enum.Enum):
    PLANNING = "Planning"
    ACTIVE = "Active"
    PENDING_APPROVAL = "Pending Approval"
    DONE = "Done"
    ARCHIVED = "Archived"


class ProjectPriority(str, enum.Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


# Many-to-many association table for projects and departments
# A project can span multiple departments
project_department = Table(
    "project_department",
    Base.metadata,
    Column("project_id", Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
    Column("department_id", Integer, ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True),
)


# Phase 3: a project runs at one or more Stations and can belong to several Divisions.
project_station = Table(
    "project_station",
    Base.metadata,
    Column("project_id", Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
    Column("station_id", Integer, ForeignKey("stations.id", ondelete="CASCADE"), primary_key=True),
)
project_division = Table(
    "project_division",
    Base.metadata,
    Column("project_id", Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
    Column("division_id", Integer, ForeignKey("divisions.id", ondelete="CASCADE"), primary_key=True),
)


class ProjectTeam(Base):
    """
    Association table for project team members with metadata.
    Tracks who added each team member and when.
    """
    __tablename__ = "project_team"

    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    added_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    added_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    project = relationship("Project", back_populates="team_members")
    user = relationship("User", foreign_keys=[user_id])
    adder = relationship("User", foreign_keys=[added_by])


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(Enum(ProjectStatus), default=ProjectStatus.PLANNING, nullable=False)
    priority = Column(Enum(ProjectPriority), default=ProjectPriority.MEDIUM, nullable=False)
    start_date = Column(DateTime(timezone=True), nullable=True)
    due_date = Column(DateTime(timezone=True), nullable=True)
    color = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)

    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    lead_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    team_approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    team_approved_at = Column(DateTime(timezone=True), nullable=True)
    closing_notes = Column(Text, nullable=True)
    reopened_reason = Column(Text, nullable=True)
    reopened_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reopened_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships - must specify foreign_keys= since multiple FKs point to User
    creator = relationship("User", foreign_keys=[created_by])
    lead = relationship("User", foreign_keys=[lead_id])
    team_approver = relationship("User", foreign_keys=[team_approved_by])
    reopener = relationship("User", foreign_keys=[reopened_by])

    # Many-to-many relationships
    departments = relationship("Department", secondary=project_department, back_populates="projects")
    # Always loaded with the project ("selectin"): every scope check needs the stations.
    stations = relationship("Station", secondary=project_station, lazy="selectin", order_by="Station.name", passive_deletes=True)
    divisions = relationship("Division", secondary=project_division, lazy="selectin", order_by="Division.name", passive_deletes=True)
    team_members = relationship("ProjectTeam", back_populates="project", cascade="all, delete-orphan")

    # One-to-many relationship with tasks
    tasks = relationship("Task", back_populates="project")

    # One-to-many relationship with reports
    reports = relationship("Report", back_populates="project", cascade="all, delete-orphan")

    # One-to-many relationship with milestones
    milestones = relationship("Milestone", back_populates="project", cascade="all, delete-orphan")

    # One-to-many relationship with attachments
    attachments = relationship("Attachment", back_populates="project")

    # One-to-many relationship with zoom meetings
    zoom_meetings = relationship("ZoomMeeting", back_populates="project", foreign_keys="ZoomMeeting.project_id", cascade="all, delete-orphan")
