"""
App configuration, loaded from environment variables (or a .env file).
Using pydantic-settings means we get validation + type hints for free —
if DATABASE_URL is missing, the app will fail fast at startup with a
clear error instead of a confusing crash later.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Note: "postgresql+asyncpg" (not plain "postgresql") — this tells
    # SQLAlchemy to use the async asyncpg driver instead of the sync psycopg2 one.
    DATABASE_URL: str = "postgresql+asyncpg://taskmanager:taskmanager@localhost:5432/taskmanager"
    SECRET_KEY: str = "change-me-please-this-signs-your-jwt-tokens"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ENV: str = "development"
    GOTENBERG_URL: str = "http://localhost:3000"
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_STARTTLS: bool = True
    RESET_REQUESTS_PER_IP: int = 20  # forgot/reset password requests per network address per 15 minutes  # Gmail / Hostinger need it; only a local test mail server turns it off
    EMAIL_ADDRESS: str = ""
    EMAIL_PASSWORD: str = ""
    EMAIL_REPLY_TO: str = ""
    FRONTEND_URL: str = "http://localhost:5173"
    ZOOM_ACCOUNT_ID: str = ""
    ZOOM_CLIENT_ID: str = ""
    ZOOM_CLIENT_SECRET: str = ""
    ZOOM_WEBHOOK_SECRET_TOKEN: str = ""
    ZOOM_FALLBACK_HOST_EMAIL: str = ""  # old name; still read if ZOOM_HOST_EMAILS is empty
    # Company Zoom account(s) that host every meeting the app creates, comma separated.
    # One licensed account can run one meeting at a time; add more emails when you buy more licences.
    ZOOM_HOST_EMAILS: str = ""
    ZOOM_HOST_KEY: str = ""                 # shown only to a meeting's organiser
    ZOOM_MEETING_GAP_MINUTES: int = 10      # kept free after each Zoom meeting
    ZOOM_JOIN_MINUTES_BEFORE: int = 5       # invitees may enter this many minutes early (0, 5, 10 or 15)
    ZOOM_RECORDING_KEEP_DAYS: int = 30      # match "Delete cloud recordings after" in Zoom
    ZOOM_REQUIRE_SIGNED_IN: bool = True     # only people signed in to Zoom (account's authentication option) may join
    ZOOM_API_BASE: str = "https://api.zoom.us/v2"
    ZOOM_OAUTH_URL: str = "https://zoom.us/oauth/token"
    MEETING_REMINDERS: bool = True          # emails 24 h and 15 min before

    class Config:
        env_file = ".env"


settings = Settings()
