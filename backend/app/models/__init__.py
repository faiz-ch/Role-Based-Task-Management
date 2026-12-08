"""
Importing all models here means one `import app.models` line elsewhere
registers everything with SQLAlchemy's Base.metadata — needed so
Base.metadata.create_all() (and later, Alembic migrations) knows about
every table.
"""
from app.models.user import User
from app.models.role import Role, Permission, role_permission, role_assignable_role
from app.models.task import Task, TaskStatus, TaskPriority, TaskTeam
from app.models.department import Department
from app.models.organization import Area, Station, Division, station_department
from app.models.category import Category, category_permission
from app.models.attachment import Attachment
from app.models.project import Project, ProjectStatus, ProjectPriority, ProjectTeam, project_department
from app.models.milestone import Milestone, MilestoneStatus
from app.models.subtask import SubTask, SubTaskAssignee
from app.models.report import Report
from app.models.activity_log import ActivityLog
from app.models.comment import Comment
from app.models.zoom_meeting import (ZoomMeeting, ZoomMeetingInvitee, ZoomMeetingParticipant, ZoomMeetingRecording,
    MeetingSeries, MeetingSeriesAudience, MeetingSeriesPerson, MeetingAgendaItem, MeetingAction, MeetingTranscript)
from app.models.approval import ApprovalType, ProjectApproval, ApprovalEvent, approval_type_role, approval_type_user
from app.models.budget import TaskBudget, SubtaskBudget
from app.models.password_reset import PasswordResetCode
