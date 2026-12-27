from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi import status as http_status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from hiresense.admin.api import router as admin_router
from hiresense.agenda.api import router as agenda_router
from hiresense.analytics.api import router as analytics_router
from hiresense.applications.api.routes import router as applications_router
from hiresense.autohunt.api import router as autohunt_router
from hiresense.autopilot.api import router as autopilot_router
from hiresense.claims.api import router as claims_router
from hiresense.composition import (
    MatchingDimensionScorerAdapter,
    build_admin,
    build_agenda,
    build_analytics,
    build_applications,
    build_autohunt,
    build_autopilot,
    build_claims,
    build_cover_letter_templates,
    build_identity,
    build_inbox,
    build_ingestion,
    build_interview,
    build_matching,
    build_network,
    build_notifications,
    build_opportunities,
    build_optimization,
    build_outreach,
    build_portfolio,
    build_preference,
    build_profile,
    build_research,
    build_scheduler,
    build_shared_infra,
    build_submission,
    build_tracking,
)
from hiresense.cover_letter_templates.api import router as cover_letter_templates_router
from hiresense.identity.api import router as auth_router
from hiresense.inbox.api import router as inbox_router
from hiresense.inbox.domain.signal_state import SignalState
from hiresense.ingestion.api import router as ingestion_router
from hiresense.ingestion.domain.job_signals import warm_job_signals
from hiresense.interview.api import pitch_router
from hiresense.interview.api import router as interview_router
from hiresense.interview.domain import (
    InterviewPrepError,
    PitchCoachError,
    PitchCoachUnavailableError,
)
from hiresense.matching.api import router as matching_router
from hiresense.network.api import router as network_router
from hiresense.notifications.api import router as notifications_router
from hiresense.opportunities.api import router as opportunities_router
from hiresense.optimization.api import router as optimization_router
from hiresense.optimization.domain import OptimizationError
from hiresense.outreach.api import router as outreach_router
from hiresense.portfolio.api import router as portfolio_router
from hiresense.preference.api import router as preference_router
from hiresense.profile.api import router as profile_router
from hiresense.research.api import router as research_router
from hiresense.scheduler.api import router as scheduler_router
from hiresense.shared.config import Settings
from hiresense.shared.kernel import (
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    register_domain_exception_handlers,
)
from hiresense.shared.observability import setup_telemetry
from hiresense.shared.ports import LLMTimeoutError
from hiresense.submission.api import router as submission_router
from hiresense.tracking.api import router as tracking_router


def create_app() -> FastAPI:
    settings = Settings()
    http_client = httpx.AsyncClient(timeout=settings.http_timeout)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Start the in-app scheduler only when explicitly enabled (exactly one
        # process should set SCHEDULER_ENABLED). A startup failure is logged but
        # must not stop the app from serving requests.
        runner = getattr(app.state, "scheduler_runner", None)
        if settings.scheduler_enabled and runner is not None:
            try:
                runner.start()
            except Exception:  # noqa: BLE001 - scheduler must not block boot
                logging.getLogger(__name__).exception("Scheduler failed to start")
        # Daemon thread: it must delay neither startup nor shutdown.
        threading.Thread(
            target=warm_job_signals,
            args=(
                app.state.ingestion.get_job_query().list_jobs,
                app.state.ingestion.get_portal_scanner().list_jobs,
            ),
            name="warm-job-signals",
            daemon=True,
        ).start()
        yield
        if settings.scheduler_enabled and runner is not None:
            try:
                runner.shutdown()
            except Exception:  # noqa: BLE001 - teardown must not raise
                pass
        # Drain in-flight event handlers before tearing infrastructure down so
        # events published late in a request aren't silently dropped.
        event_bus = getattr(app.state, "event_bus", None)
        if event_bus is not None:
            await event_bus.aclose(timeout=settings.event_bus_drain_timeout_seconds)
        await http_client.aclose()
        # Flush and shut down any OTel providers set up by setup_telemetry. No-op
        # when telemetry is disabled (no providers were stored). Guarded so a
        # shutdown failure never breaks app teardown.
        for provider in getattr(app.state, "otel_providers", []):
            shutdown = getattr(provider, "shutdown", None)
            if shutdown is not None:
                try:
                    shutdown()
                except Exception:  # noqa: BLE001 - teardown must not raise
                    pass

    app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=settings.cors_allow_methods,
        allow_headers=settings.cors_allow_headers,
    )
    app.add_middleware(SecurityHeadersMiddleware)

    # Map typed domain errors (NotFoundError/ConflictError/ValidationError) to
    # HTTP statuses in one place, so routers derive status from exception type
    # rather than substring-matching messages.
    register_domain_exception_handlers(app)

    # A stalled LLM provider call is aborted by the per-call timeout (issue #139)
    # and raises LLMTimeoutError; map it to 504 Gateway Timeout so the client
    # gets a clean error instead of the request hanging on the async worker.
    @app.exception_handler(LLMTimeoutError)
    async def _llm_timeout_handler(_request: Request, exc: LLMTimeoutError) -> JSONResponse:
        logging.getLogger(__name__).warning(
            "LLM call timed out after %.1fs (provider=%s model=%s)",
            exc.timeout,
            exc.provider,
            exc.model,
        )
        return JSONResponse(status_code=504, content={"detail": "LLM request timed out"})

    # CV optimization failed (LLM error / non-JSON / bad change shape). Surface a
    # 503 instead of silently persisting the unoptimized CV as a success (#142).
    @app.exception_handler(OptimizationError)
    async def _optimization_error_handler(
        _request: Request, exc: OptimizationError
    ) -> JSONResponse:
        logging.getLogger(__name__).warning("CV optimization failed: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "CV optimization failed"})

    # Interview prep generation failed. Surface a 503 instead of persisting the
    # "temporarily unavailable" placeholder as if it were real prep (#147).
    @app.exception_handler(InterviewPrepError)
    async def _interview_prep_error_handler(
        _request: Request, exc: InterviewPrepError
    ) -> JSONResponse:
        logging.getLogger(__name__).warning("Interview prep generation failed: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Interview prep generation failed"})

    # 503 means "configure an LLM"; an unusable model reply is a 502 worth retrying.
    @app.exception_handler(PitchCoachError)
    async def _pitch_coach_error_handler(_request: Request, exc: PitchCoachError) -> JSONResponse:
        logging.getLogger(__name__).warning("Pitch coach failed: %s", exc)
        if isinstance(exc, PitchCoachUnavailableError):
            return JSONResponse(status_code=503, content={"detail": "LLM is not configured"})
        return JSONResponse(
            status_code=502, content={"detail": "The coach gave an unusable reply. Try again."}
        )

    app.state.settings = settings

    # Per-client-IP limiter for LLM/network-heavy endpoints (see
    # enforce_expensive_rate_limit). None disables enforcement.
    app.state.rate_limiter = (
        SlidingWindowRateLimiter(
            max_requests=settings.rate_limit_max_requests,
            window_seconds=settings.rate_limit_window_seconds,
        )
        if settings.rate_limit_enabled
        else None
    )

    # Dedicated, stricter per-client-IP limiter for POST /auth/login (see
    # enforce_login_rate_limit), separate from the expensive bucket so brute-force
    # throttling of the admin credential can't be loosened by other traffic. None
    # disables enforcement.
    app.state.login_rate_limiter = (
        SlidingWindowRateLimiter(
            max_requests=settings.login_rate_limit_max_requests,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        if settings.login_rate_limit_enabled
        else None
    )

    # Initialize observability (traces/metrics/logs) before any engine/client
    # is built so auto-instrumentation can hook them. No-op when disabled.
    setup_telemetry(app, settings)

    infra = build_shared_infra(settings, http_client)
    # Exposed for the lifespan drain above.
    app.state.event_bus = infra.event_bus

    # --- Admin (owns the tracked-LLM factory the other modules share) ---
    admin = build_admin(infra)
    tracked = admin.tracked
    app.state.admin_provider = admin.provider
    app.include_router(admin_router)

    # --- Identity ---
    app.state.identity = build_identity(settings)
    app.include_router(auth_router)

    # --- Preference (taste-vector learning; consumed by ingestion pre-ranking) ---
    preference = build_preference(infra, tracked)
    app.state.preference = preference.provider
    app.include_router(preference_router)

    # --- Ingestion (uses the tracked-LLM factory for match scoring) ---
    ingestion = build_ingestion(infra, tracked, preference_query=preference.service)
    app.state.ingestion = ingestion.provider
    app.include_router(ingestion_router)

    # Two-phase wiring: ingestion is built after preference, so attach the
    # job-title lookup used by the LLM explanation summary now.
    preference.service.attach_job_lookup(ingestion.job_query)

    # --- Profile ---
    profile = build_profile(infra, tracked)
    app.state.profile = profile.provider
    app.include_router(profile_router)

    # --- Claims ledger (candidate assertions + their verification evidence) ---
    claims = build_claims(infra)
    app.state.claims = claims.provider
    app.include_router(claims_router)

    # --- Portfolio (external proof-of-work sources; optional) ---
    portfolio = build_portfolio(infra)
    if portfolio is not None:
        app.state.portfolio = portfolio.provider
    # Router is always mounted: with no provider the endpoints degrade
    # (sync → 503, projects → empty) instead of 404ing the frontend card.
    app.include_router(portfolio_router)

    # --- Network (LinkedIn connections import; always built — upload-driven) ---
    network = build_network(infra)
    app.state.network = network.provider
    app.include_router(network_router)

    # --- Matching ---
    matching = build_matching(
        infra,
        tracked,
        preference=preference.service,
        claim_service=claims.service,
    )
    app.state.matching = matching.provider
    app.include_router(matching_router)

    # Two-phase wiring (mirrors attach_job_lookup): matching is built after the
    # preference service, so attach the dimension scorer used to snapshot
    # per-job dimension scores onto outcome signals at record time. Absent this
    # (or when it returns None) no signal carries scores -> weight_overrides
    # stays empty -> matching composite is byte-identical to today.
    preference.service.attach_dimension_scorer(
        MatchingDimensionScorerAdapter(
            evaluator=matching.dimension_evaluator,
            job_lookup=ingestion.job_query,
            profile_service=profile.service,
        )
    )

    # --- Optimization ---
    optimization = build_optimization(infra, tracked, claim_service=claims.service)
    app.state.optimization = optimization.provider
    app.include_router(optimization_router)

    # --- Tracking ---
    tracking = build_tracking(infra, ingestion.job_query)
    app.state.tracking = tracking.provider
    app.include_router(tracking_router)

    # --- Auto-Hunt (scheduled digest of new taste-ranked matches) ---
    autohunt = build_autohunt(
        infra, ingestion.boards_jobs_repo, ingestion.pre_ranker, profile.service
    )
    app.state.autohunt = autohunt.provider
    app.include_router(autohunt_router)

    # --- Analytics (read-only funnel + market + skill-gap) ---
    analytics = build_analytics(
        infra, profile.service, tracking.status_history_read, tracking_read=tracking.service
    )
    app.state.analytics = analytics.provider
    app.include_router(analytics_router)

    # --- Opportunities (conferences, CFPs, grants, curated funded events) ---
    opportunities = build_opportunities(infra)
    app.state.opportunities = opportunities.provider
    app.include_router(opportunities_router)

    # --- Interview ---
    interview = build_interview(infra, tracked)
    app.state.interview = interview.provider
    app.include_router(interview_router)
    app.include_router(pitch_router)

    # --- Cover letter templates ---
    app.state.cover_letter_templates = build_cover_letter_templates(infra)
    app.include_router(cover_letter_templates_router)

    # --- Applications (depends on most of the above) ---
    app.state.applications_provider = build_applications(
        infra,
        tracked,
        tracking_service=tracking.service,
        job_query=ingestion.job_query,
        match_analyzer=matching.match_analyzer,
        cv_optimizer=optimization.cv_optimizer,
        interview_prep_service=interview.prep_service,
        profile_service=profile.service,
        portfolio_citation=portfolio.provider.get_citation_service()
        if portfolio is not None
        else None,
        claim_service=claims.service,
        cover_letter_templates=app.state.cover_letter_templates.get_service(),
    )
    app.include_router(applications_router)

    # --- Research ---
    research = build_research(infra, tracked)
    app.state.research = research
    app.include_router(research_router)

    # --- Outreach (generation + outreach-event tracking + follow-up nudges) ---
    outreach = build_outreach(
        infra,
        tracked,
        tracking.service,
        profile.service,
        research.get_research_service(),
        portfolio_citation=portfolio.provider.get_citation_service()
        if portfolio is not None
        else None,
    )
    app.state.outreach = outreach.provider
    app.include_router(outreach_router)

    # --- Notifications (Autopilot Phase 2: digest + failure-alert email) ---
    notifications = build_notifications(settings)
    app.state.notifications = notifications.provider
    app.include_router(notifications_router)

    # --- Inbox (Autopilot Phase 3: inbound email -> tracking signals) ---
    inbox = build_inbox(
        infra,
        tracked,
        tracking_service=tracking.service,
        notification_service=notifications.service,
    )
    app.state.inbox = inbox.provider
    app.include_router(inbox_router)

    # --- Agenda (daily to-do list + interview rounds; derived from the modules above) ---
    agenda = build_agenda(
        infra,
        tracking_service=tracking.service,
        status_history=tracking.status_history_read,
        outreach_repo=outreach.repository,
        job_query=ingestion.job_query,
        count_pending_signals=lambda: inbox.provider.get_repo().count(SignalState.PENDING),
        has_profile=profile.service.has_profile,
        has_jobs=lambda: (
            ingestion.boards_jobs_repo.has_any() or ingestion.portals_jobs_repo.has_any()
        ),
    )
    app.state.agenda = agenda.provider
    app.include_router(agenda_router)

    # --- Submission queue (Autopilot Phase 5: auto-apply) ---
    submission = build_submission(
        infra,
        tracked,
        profile_service=profile.service,
        claim_service=claims.service,
        job_query=ingestion.job_query,
        notification_service=notifications.service,
    )
    if submission is not None:
        app.state.submission = submission.provider
        app.include_router(submission_router)

    # --- Autopilot pipeline (Phase 4: auto-draft applications for top matches) ---
    autopilot = build_autopilot(
        infra,
        applications_provider=app.state.applications_provider,
        latest_digest=autohunt.service.latest,
        job_query=ingestion.job_query,
        notification_service=notifications.service,
        submission_service=submission.service if submission is not None else None,
    )
    if autopilot is not None:
        app.state.autopilot = autopilot.provider
        app.include_router(autopilot_router)

    # --- Scheduler (Autopilot Phase 1: self-drive the recurring pipeline) ---
    scheduler_build = build_scheduler(
        settings=settings,
        sync_session_factory=infra.sync_session_factory,
        ingestion_orchestrator=ingestion.orchestrator,
        revalidation_service=ingestion.revalidation_service,
        autohunt_service=autohunt.service,
        outreach_service=outreach.provider.get_outreach_service(),
        notification_service=notifications.service,
        inbox_processing_service=inbox.service,
        autopilot_pipeline_service=autopilot.service if autopilot is not None else None,
        opportunities_service=opportunities.service,
        agenda_service=agenda.service,
    )
    app.state.scheduler = scheduler_build.provider
    app.state.scheduler_runner = scheduler_build.runner
    app.include_router(scheduler_router)

    # --- Health check ---
    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def readiness() -> dict[str, str]:
        """Report whether the API can reach its required database dependency."""
        try:
            with infra.sync_session_factory() as session:
                session.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - health endpoint must never leak details
            logging.getLogger(__name__).warning("Readiness check failed: %s", type(exc).__name__)
            from fastapi import HTTPException

            raise HTTPException(
                status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="database unavailable",
            ) from exc
        return {"status": "ready"}

    return app
