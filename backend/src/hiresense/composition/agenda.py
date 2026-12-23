from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from hiresense.agenda.api.provider import AgendaProvider
from hiresense.agenda.domain import AgendaPolicy, AgendaService, InterviewScheduleService
from hiresense.agenda.infrastructure import AgendaSnoozeRepository, InterviewRoundRepository
from hiresense.composition.shared_infra import SharedInfra


@dataclass(frozen=True)
class AgendaBuild:
    provider: AgendaProvider
    service: AgendaService


def build_agenda(
    infra: SharedInfra,
    *,
    tracking_service: Any,
    status_history: Any,
    outreach_repo: Any,
    job_query: Any,
    count_pending_signals: Callable[[], int],
    has_profile: Callable[[], bool],
    has_jobs: Callable[[], bool],
) -> AgendaBuild:
    s = infra.settings
    rounds = InterviewRoundRepository(session_factory=infra.sync_session_factory)
    service = AgendaService(
        tracking_service=tracking_service,
        status_history=status_history,
        outreach_repo=outreach_repo,
        rounds=rounds,
        snoozes=AgendaSnoozeRepository(session_factory=infra.sync_session_factory),
        policy=AgendaPolicy(
            followup_days=s.agenda_followup_days,
            no_response_days=s.agenda_no_response_days,
            apply_after_days=s.agenda_apply_after_days,
            interview_horizon_days=s.agenda_interview_horizon_days,
            stale_posting_days=s.agenda_stale_posting_days,
            weekly_goal=s.agenda_weekly_application_goal,
        ),
        jobs_by_id=job_query.get_jobs_by_ids,
        count_pending_signals=count_pending_signals,
        has_profile=has_profile,
        has_jobs=has_jobs,
    )
    provider = AgendaProvider(
        agenda_service=service,
        schedule_service=InterviewScheduleService(rounds=rounds, tracking_service=tracking_service),
    )
    return AgendaBuild(provider=provider, service=service)
