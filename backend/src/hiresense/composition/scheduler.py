from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from hiresense.scheduler.api.provider import SchedulerProvider
from hiresense.scheduler.domain import JobDefinition, JobRunner
from hiresense.scheduler.infrastructure import (
    ApschedulerRunner,
    JobRunRepositoryImpl,
    JobToggleRepositoryImpl,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SchedulerBuild:
    provider: SchedulerProvider
    runner: ApschedulerRunner


def _digest_count(result: Any) -> int | None:
    return getattr(result, "job_count", None)


def _autohunt_job(autohunt_service: Any, notification_service: Any):
    """The autohunt job: run, and on new matches (job_count > 0) fire a digest
    notification. Returns the Digest unchanged so count_items still works."""

    async def _run():
        digest = await autohunt_service.run()
        if notification_service is not None and getattr(digest, "job_count", 0) > 0:
            # Best-effort: a notifier error must never flip a SUCCESSFUL autohunt
            # into a recorded FAILURE (which would fire a false failure-alert).
            try:
                await notification_service.notify_new_matches(digest)
            except Exception:  # noqa: BLE001 - digest notification is best-effort
                logger.exception("Autohunt digest notification failed")
        return digest

    return _run


def _agenda_job(agenda_service: Any, notification_service: Any):
    """Build today's agenda and email it (best-effort, like every notify_*)."""

    async def _run():
        agenda = await asyncio.to_thread(agenda_service.build)
        if notification_service is not None:
            await notification_service.notify_agenda(agenda)
        return agenda

    return _run


def build_scheduler(
    *,
    settings: Any,
    sync_session_factory: Any,
    ingestion_orchestrator: Any,
    revalidation_service: Any,
    autohunt_service: Any,
    outreach_service: Any,
    notification_service: Any = None,
    inbox_processing_service: Any = None,
    autopilot_pipeline_service: Any = None,
    opportunities_service: Any = None,
    agenda_service: Any = None,
) -> SchedulerBuild:
    definitions = [
        JobDefinition(
            name="ingestion_fetch",
            # Bare `ingestion_orchestrator.run` would record every scheduled
            # pass as a manual fetch; the lambda is what makes the two
            # distinguishable in the run history.
            run=lambda: ingestion_orchestrator.run(trigger="scheduler"),
            cron=settings.ingestion_schedule,
            interval_hours=None,
            count_items=len,
        ),
        JobDefinition(
            name="revalidation_sweep",
            run=revalidation_service.sweep,
            cron=None,
            interval_hours=settings.job_revalidation_interval_hours,
            count_items=len,
        ),
        JobDefinition(
            name="autohunt_digest",
            run=_autohunt_job(autohunt_service, notification_service),
            cron=settings.autohunt_schedule,
            interval_hours=None,
            count_items=_digest_count,
        ),
        JobDefinition(
            name="outreach_followups",
            # Compute-only: surfaces due nudges; never sends (Phase 5 gates send).
            run=_as_async(outreach_service.due_followups),
            cron=settings.outreach_followup_schedule,
            interval_hours=None,
            count_items=len,
        ),
    ]
    if agenda_service is not None:
        definitions.append(
            JobDefinition(
                name="agenda_digest",
                run=_agenda_job(agenda_service, notification_service),
                cron=settings.agenda_digest_schedule,
                interval_hours=None,
                count_items=lambda agenda: len(agenda.items),
            )
        )
    if opportunities_service is not None:
        definitions.append(
            JobDefinition(
                name="opportunities_ingest",
                run=opportunities_service.run,
                cron=settings.opportunities_schedule,
                interval_hours=None,
                count_items=lambda r: (
                    (r or {}).get("inserted", 0)
                    + (r or {}).get("updated", 0)
                    + (r or {}).get("reopened", 0)
                    if isinstance(r, dict)
                    else None
                ),
            )
        )
    if inbox_processing_service is not None:
        definitions.append(
            JobDefinition(
                name="inbox_scan",
                run=inbox_processing_service.run,
                cron=settings.inbox_scan_schedule,
                interval_hours=None,
                count_items=lambda n: n if isinstance(n, int) else None,
            )
        )
    if autopilot_pipeline_service is not None:
        definitions.append(
            JobDefinition(
                name="autopilot_pipeline",
                run=autopilot_pipeline_service.run,
                cron=settings.autopilot_pipeline_schedule,
                interval_hours=None,
                count_items=lambda r: getattr(r, "created", None),
            )
        )
    run_repo = JobRunRepositoryImpl(
        session_factory=sync_session_factory,
        retention_days=settings.scheduler_run_retention_days,
    )
    toggle_repo = JobToggleRepositoryImpl(session_factory=sync_session_factory)
    job_runner = JobRunner(
        definitions=definitions,
        run_repo=run_repo,
        toggle_repo=toggle_repo,
        failure_notifier=notification_service,
    )
    runner = ApschedulerRunner(job_runner=job_runner, definitions=definitions)
    provider = SchedulerProvider(
        definitions=definitions, runner=runner, run_repo=run_repo, toggle_repo=toggle_repo
    )
    return SchedulerBuild(provider=provider, runner=runner)


def _as_async(sync_fn):
    """Adapt a sync callable (OutreachService.due_followups) to the async job
    signature the runner expects."""

    async def _wrapped():
        return sync_fn()

    return _wrapped
