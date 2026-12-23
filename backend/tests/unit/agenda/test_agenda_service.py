from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from hiresense.agenda.domain import (
    AgendaItemKind,
    AgendaPolicy,
    AgendaPriority,
    AgendaService,
    AgendaSnooze,
    InterviewOutcome,
    InterviewRound,
)
from hiresense.outreach.domain import OutreachEvent, OutreachEventKind
from hiresense.tracking.domain.models import TrackedApplication

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
POLICY = AgendaPolicy(
    followup_days=7,
    no_response_days=30,
    apply_after_days=1,
    interview_horizon_days=14,
    stale_posting_days=45,
    weekly_goal=5,
)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def application(status: str, **fields) -> TrackedApplication:
    defaults = {"id": uuid.uuid4(), "title": "Engineer", "company": "Acme", "created_at": ago(60)}
    return TrackedApplication(**{**defaults, "status": status, **fields})


def interview(app: TrackedApplication, at: datetime, **fields) -> InterviewRound:
    return InterviewRound(id=uuid.uuid4(), application_id=app.id, scheduled_at=at, **fields)


def event(app: TrackedApplication, kind: OutreachEventKind, days: float) -> OutreachEvent:
    return OutreachEvent(application_id=app.id, kind=kind, created_at=ago(days))


class _Outreach:
    def __init__(self, events):
        self._events = sorted(events, key=lambda e: e.created_at)

    def latest_per_application(self, kind=None):
        latest = {e.application_id: e for e in self._events if kind is None or e.kind is kind}
        return list(latest.values())


class _Snoozes:
    def __init__(self, snoozes):
        self.items = list(snoozes)

    def upsert(self, snooze):
        self.items.append(snooze)

    def list_active(self, now):
        return [s for s in self.items if s.until > now]


def build(apps, *, rounds=(), events=(), history=(), snoozes=(), jobs=None) -> AgendaService:
    return AgendaService(
        tracking_service=SimpleNamespace(list=lambda: list(apps), get=lambda _id: apps[0]),
        status_history=SimpleNamespace(list_history=lambda: list(history)),
        outreach_repo=_Outreach(events),
        rounds=SimpleNamespace(list_all=lambda: list(rounds)),
        snoozes=_Snoozes(snoozes),
        policy=POLICY,
        jobs_by_id=lambda ids: jobs or {},
        count_pending_signals=lambda: 2,
        has_profile=lambda: True,
        has_jobs=lambda: False,
        clock=lambda: NOW,
    )


def kinds(service: AgendaService) -> list[AgendaItemKind]:
    return [item.kind for item in service.build().items]


@pytest.mark.parametrize(
    ("days", "expected"),
    [(6, []), (7, [AgendaItemKind.FOLLOW_UP]), (30, [AgendaItemKind.NO_RESPONSE])],
)
def test_silence_after_applying_escalates(days, expected):
    assert kinds(build([application("applied", applied_at=ago(days))])) == expected


def test_a_follow_up_doubles_the_cadence():
    app = application("applied", applied_at=ago(20))
    assert kinds(build([app], events=[event(app, OutreachEventKind.FOLLOWED_UP, 13)])) == []
    assert kinds(build([app], events=[event(app, OutreachEventKind.FOLLOWED_UP, 14)])) == [
        AgendaItemKind.FOLLOW_UP
    ]


def test_our_own_messages_do_not_reset_employer_silence_but_a_reply_does():
    app = application("applied", applied_at=ago(40))
    ours = event(app, OutreachEventKind.FOLLOWED_UP, 1)
    assert kinds(build([app], events=[ours])) == [AgendaItemKind.NO_RESPONSE]
    # The reply stays relevant even though a later message of ours is "latest".
    reply = event(app, OutreachEventKind.REPLIED, 5)
    assert kinds(build([app], events=[reply, ours])) == []


def test_status_history_counts_as_activity():
    app = application("interviewing", applied_at=ago(50))
    moved = SimpleNamespace(application_id=app.id, changed_at=ago(3))
    assert kinds(build([app], history=[moved])) == []


@pytest.mark.parametrize(
    ("hours", "priority"), [(24, AgendaPriority.URGENT), (24 * 5, AgendaPriority.NORMAL)]
)
def test_upcoming_interview_priority_depends_on_how_soon(hours, priority):
    app = application("interviewing", applied_at=ago(20))
    booked = interview(app, NOW + timedelta(hours=hours))
    items = build([app], rounds=[booked]).build().items
    # Exactly one item: a booked round also suppresses the follow-up nudge.
    assert [(i.kind, i.priority) for i in items] == [(AgendaItemKind.INTERVIEW_UPCOMING, priority)]
    assert items[0].interview_id == booked.id


def test_interview_beyond_horizon_is_hidden_and_in_progress_is_still_upcoming():
    app = application("interviewing", applied_at=ago(2))
    assert kinds(build([app], rounds=[interview(app, NOW + timedelta(days=15))])) == []
    running = interview(app, NOW - timedelta(minutes=30), duration_minutes=60)
    assert kinds(build([app], rounds=[running])) == [AgendaItemKind.INTERVIEW_UPCOMING]


def test_finished_interview_asks_for_debrief_until_outcome_recorded():
    app = application("interviewing", applied_at=ago(20))
    assert kinds(build([app], rounds=[interview(app, ago(1))])) == [
        AgendaItemKind.INTERVIEW_DEBRIEF
    ]
    done = interview(app, ago(1), outcome=InterviewOutcome.PASSED)
    assert kinds(build([app], rounds=[done])) == []


def test_saved_job_prompts_to_apply_and_warns_when_old():
    assert kinds(build([application("saved", created_at=ago(0.5))])) == []
    fresh = build([application("saved", created_at=ago(3))]).build().items[0]
    assert fresh.kind is AgendaItemKind.APPLY
    assert "3 days" in fresh.reason
    old = build([application("saved", created_at=ago(3), posted_date=ago(90))]).build().items[0]
    assert "careers page" in old.reason


def test_saved_job_whose_posting_closed():
    app = application("saved", job_id=uuid.uuid4())
    jobs = {str(app.job_id): SimpleNamespace(status="closed", posted_date=None)}
    assert kinds(build([app], jobs=jobs)) == [AgendaItemKind.POSTING_CLOSED]


@pytest.mark.parametrize("status", ["accepted", "rejected"])
def test_closed_applications_never_appear(status):
    app = application(status, applied_at=ago(90))
    assert kinds(build([app], rounds=[interview(app, NOW + timedelta(hours=1))])) == []


def test_items_are_ordered_by_priority_then_age():
    offer = application("offered")
    older = application("applied", applied_at=ago(12))
    newer = application("applied", applied_at=ago(8))
    dead = application("applied", applied_at=ago(50))
    ids = [i.application_id for i in build([dead, newer, older, offer]).build().items]
    assert ids == [offer.id, older.id, newer.id, dead.id]


def test_snooze_hides_only_that_kind_and_only_until_it_expires():
    app = application("applied", applied_at=ago(10))
    service = build([app])
    service.snooze(app.id, AgendaItemKind.APPLY, 3)
    assert kinds(service) == [AgendaItemKind.FOLLOW_UP]
    service.snooze(app.id, AgendaItemKind.FOLLOW_UP, 3)
    assert kinds(service) == []
    expired = AgendaSnooze(application_id=app.id, kind=AgendaItemKind.FOLLOW_UP, until=ago(1))
    assert kinds(build([app], snoozes=[expired])) == [AgendaItemKind.FOLLOW_UP]


def test_pipeline_numbers_and_setup():
    agenda = build(
        [
            application("saved"),
            application("applied", applied_at=ago(2)),
            application("interviewing", applied_at=ago(20)),
            application("offered", applied_at=ago(25)),
            application("rejected", applied_at=ago(6)),
        ]
    ).build()
    pipeline = agenda.pipeline
    assert (pipeline.applied_last_7_days, pipeline.active) == (2, 3)
    assert (pipeline.interviewing, pipeline.offers, pipeline.weekly_goal) == (1, 1, 5)
    assert agenda.pending_inbox_signals == 2
    assert {s.key: s.done for s in agenda.setup} == {
        "profile": True,
        "jobs": False,
        "application": True,
    }
