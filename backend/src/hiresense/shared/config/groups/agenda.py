from pydantic import Field
from pydantic_settings import BaseSettings


class AgendaSettings(BaseSettings):
    """Daily agenda: when an application needs attention, and the morning email."""

    # Suggest a follow-up this many days after applying (or the last contact).
    # Doubled once a follow-up has been sent.
    agenda_followup_days: int = Field(default=7, ge=1, le=90)
    # Treat an application as probably dead after this much employer silence.
    agenda_no_response_days: int = Field(default=30, ge=1, le=365)
    # Remind about a saved job that has not been applied to after this many days.
    agenda_apply_after_days: int = Field(default=1, ge=0, le=90)
    # How far ahead scheduled interviews appear in the agenda.
    agenda_interview_horizon_days: int = Field(default=14, ge=1, le=90)
    # Postings older than this carry a "check it is still real" warning.
    agenda_stale_posting_days: int = Field(default=45, ge=1, le=365)
    # Applications per rolling 7 days shown as the goal on the Today page.
    agenda_weekly_application_goal: int = Field(default=5, ge=1, le=200)
    # Cron for the morning agenda email (scheduler job `agenda_digest`). Sent
    # only when NOTIFICATION_EMAIL is set and there is something to do.
    agenda_digest_schedule: str = "0 8 * * *"
