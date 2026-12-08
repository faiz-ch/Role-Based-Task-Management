"""
Small, safe database upgrades that run on every startup.

create_all() makes NEW tables but never adds columns to tables that already
exist. These statements add the new columns to existing databases. Each one is
written so it can run any number of times (IF NOT EXISTS), and none removes data.
"""
from sqlalchemy import text

UPGRADES = [
    # Designation (job title) on users
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS designation VARCHAR(120)",
    # Session version on users (password reset signs out other devices)
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0",
    # Meetings (December 2026): department meetings, physical meetings, reminders, status check, minutes
    "ALTER TABLE zoom_meetings ALTER COLUMN project_id DROP NOT NULL",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS series_id INTEGER REFERENCES meeting_series(id) ON DELETE CASCADE",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS meeting_type VARCHAR(20) NOT NULL DEFAULT 'zoom'",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS venue VARCHAR(200)",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS check_after TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS check_attempts INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS reminder_day_sent_at TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS reminder_soon_sent_at TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS recording_expires_at TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS clash_note VARCHAR(300)",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS minutes_published_at TIMESTAMPTZ",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS minutes_published_by INTEGER REFERENCES users(id) ON DELETE SET NULL",
    "ALTER TABLE zoom_meetings ADD COLUMN IF NOT EXISTS linked_project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL",
    "CREATE INDEX IF NOT EXISTS ix_zoom_meetings_series_id ON zoom_meetings (series_id)",
    "CREATE INDEX IF NOT EXISTS ix_zoom_meetings_check_after ON zoom_meetings (check_after)",
    "ALTER TABLE zoom_meeting_invitees ADD COLUMN IF NOT EXISTS source VARCHAR(10) NOT NULL DEFAULT 'manual'",
    "ALTER TABLE zoom_meeting_invitees ADD COLUMN IF NOT EXISTS attendance VARCHAR(10)",
    # Meetings already scheduled before this update: check them once after they end
    "UPDATE zoom_meetings SET check_after = scheduled_start + make_interval(mins => duration_minutes + 60) "
    "WHERE check_after IS NULL AND status IN ('Scheduled', 'Started')",
]


async def run_upgrades(conn) -> None:
    for sql in UPGRADES:
        await conn.execute(text(sql))
