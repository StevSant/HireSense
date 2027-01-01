from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from hiresense.ingestion.domain.application_method import ApplicationMethod
from hiresense.ingestion.domain.job_list_criteria import JobListCriteria
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.services import IngestionOrchestrator
from hiresense.ingestion.domain.upsert_result import UpsertResult
from hiresense.ingestion.infrastructure import InMemoryJobsRepository
from hiresense.ingestion.infrastructure.jobs_repository import JobsRepository
from hiresense.ingestion.infrastructure.models import IngestedJob  # noqa: F401 (registers table)
from hiresense.shared.infrastructure.database import Base


def _make_job(title: str = "SWE", company: str = "Acme", url: str = "https://x/1") -> NormalizedJob:
    return NormalizedJob(
        id=str(uuid.uuid4()),
        title=title,
        company=company,
        description="desc",
        source="test",
        source_type="api",
        url=url,
    )


class _NoopBus:
    async def publish(self, event) -> None:  # noqa: ARG002
        pass


def test_upsert_skips_duplicate_identity() -> None:
    repo = InMemoryJobsRepository()
    job1 = _make_job()
    # Same identity inputs (source + url), different id — must be deduped.
    job2 = NormalizedJob(**{**job1.model_dump(), "id": str(uuid.uuid4())})

    assert repo.upsert(job1) == UpsertResult.INSERTED
    assert repo.upsert(job2) == UpsertResult.UNCHANGED
    assert len(repo.list_all()) == 1
    assert repo.list_all()[0].id == job1.id


def test_update_scores_persists_to_listed_job() -> None:
    repo = InMemoryJobsRepository()
    job = _make_job()
    repo.upsert(job)

    repo.update_scores(job.id, match_score=0.42, semantic_score=0.7)

    stored = repo.get_by_id(job.id)
    assert stored is not None
    assert stored.match_score == pytest.approx(0.42)
    assert stored.semantic_score == pytest.approx(0.7)


def test_prune_older_than_removes_only_stale_rows() -> None:
    repo = InMemoryJobsRepository()
    repo.upsert(_make_job(title="A", url="https://x/a"))
    repo.upsert(_make_job(title="B", url="https://x/b"))

    # Cutoff in the future — everything is "older" than that.
    future_cutoff = datetime.now(timezone.utc) + timedelta(days=1)
    removed = repo.prune_older_than(future_cutoff)
    assert len(removed) == 2  # returns deleted ids (for vector eviction)
    assert repo.list_all() == []


def test_prune_older_than_keeps_recent_rows() -> None:
    repo = InMemoryJobsRepository()
    repo.upsert(_make_job(title="A"))

    past_cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    removed = repo.prune_older_than(past_cutoff)
    assert removed == []
    assert len(repo.list_all()) == 1


@pytest.mark.asyncio
async def test_orchestrator_skips_duplicate_across_runs() -> None:
    from hiresense.ingestion.domain.models import RawJobListing
    from hiresense.shared.kernel.value_objects import SourceType

    class FakeSource:
        def source_name(self) -> str:
            return "fake"

        def source_type(self) -> SourceType:
            return SourceType.API

        def supports_snapshot_closure(self) -> bool:
            return False

        async def fetch_jobs(self, filters=None) -> list[RawJobListing]:  # noqa: ARG002
            return [
                RawJobListing(
                    source="fake",
                    source_id="1",
                    raw_data={"title": "X", "company": "Y", "url": "https://x/1"},
                )
            ]

    class FakeNormalizer:
        def normalize(self, raw: RawJobListing) -> dict:
            return {
                "title": raw.raw_data["title"],
                "company": raw.raw_data["company"],
                "description": "",
                "skills": [],
                "location": "",
                "salary_range": None,
                "url": raw.raw_data["url"],
                "language": "en",
            }

    repo = InMemoryJobsRepository()
    orchestrator = IngestionOrchestrator(
        sources=[FakeSource()],
        normalizers={"fake": FakeNormalizer()},
        event_bus=_NoopBus(),
        cooldown_seconds=0,
        repository=repo,
    )

    first = await orchestrator.run()
    second = await orchestrator.run()

    assert len(first) == 1
    # Second run sees the same source data — dedup skips it.
    assert second == []
    assert len(repo.list_all()) == 1


@pytest.fixture
def sync_session_factory():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)


@pytest.fixture
def repo(sync_session_factory):
    return JobsRepository(session_factory=sync_session_factory, bucket="boards")


def _job(repo_id: str, **over):
    base = dict(
        id=repo_id,
        title="Engineer",
        company="Acme",
        description="D",
        source="remotive",
        source_type="api",
        url="https://e.com/1",
        source_id="native-1",
    )
    base.update(over)
    return NormalizedJob(**base)


def test_upsert_inserts_then_unchanged(repo):  # `repo` = existing fixture/sync repo
    assert repo.upsert(_job("a")) == UpsertResult.INSERTED
    assert repo.upsert(_job("b")) == UpsertResult.UNCHANGED  # same identity+content


def test_upsert_updates_changed_fields_and_preserves_id(repo):
    repo.upsert(_job("a"))
    assert repo.upsert(_job("b", salary_range="$200k")) == UpsertResult.UPDATED
    stored = repo.list_all()
    assert len(stored) == 1
    assert stored[0].id == "a"  # original id preserved
    assert stored[0].salary_range == "$200k"  # field updated


def test_upsert_reopens_a_closed_job(repo):
    repo.upsert(_job("a"))
    closed = repo.list_all()[0].id
    repo.mark_closed([closed])
    result = repo.upsert(_job("b"))  # same identity re-seen
    assert result == UpsertResult.REOPENED  # signals caller to re-index
    assert repo.list_all()[0].status == "open"


def test_in_memory_repo_upsert_parity():
    mem = InMemoryJobsRepository()
    assert mem.upsert(_job("a")) == UpsertResult.INSERTED
    assert mem.upsert(_job("b")) == UpsertResult.UNCHANGED
    assert mem.upsert(_job("c", salary_range="$200k")) == UpsertResult.UPDATED
    stored = mem.list_all()
    assert len(stored) == 1 and stored[0].id == "a" and stored[0].salary_range == "$200k"
    mem.mark_closed(["a"])
    assert mem.upsert(_job("d")) == UpsertResult.REOPENED
    assert mem.list_all()[0].status == "open"


def test_bulk_upsert_mixes_insert_update_reopen_unchanged(repo):
    repo.upsert(_job("a", source_id="n1", url="https://e.com/1"))  # → UNCHANGED
    repo.upsert(_job("b", source_id="n2", url="https://e.com/2"))  # → UPDATED
    repo.upsert(_job("c", source_id="n3", url="https://e.com/3"))  # → REOPENED
    repo.mark_closed(["c"])

    outcomes = repo.bulk_upsert(
        [
            _job("x1", source_id="n1", url="https://e.com/1"),
            _job("x2", source_id="n2", url="https://e.com/2", salary_range="$200k"),
            _job("x3", source_id="n3", url="https://e.com/3"),
            _job("x4", source_id="n4", url="https://e.com/4"),  # → INSERTED
        ]
    )

    assert [o.result for o in outcomes] == [
        UpsertResult.UNCHANGED,
        UpsertResult.UPDATED,
        UpsertResult.REOPENED,
        UpsertResult.INSERTED,
    ]
    # Existing identities resolve to their stored ids; the new one keeps its own.
    assert [o.job.id for o in outcomes] == ["a", "b", "c", "x4"]
    stored = {j.source_id: j for j in repo.list_all()}
    assert stored["n2"].salary_range == "$200k"
    assert stored["n3"].status == "open"
    assert len(stored) == 4


def test_bulk_upsert_handles_in_batch_duplicate_identity(repo):
    outcomes = repo.bulk_upsert(
        [
            _job("d1", source_id="n1", url="https://e.com/1"),
            _job("d2", source_id="n1", url="https://e.com/1"),  # same identity in batch
        ]
    )
    assert outcomes[0].result == UpsertResult.INSERTED
    assert outcomes[1].result == UpsertResult.UNCHANGED
    assert outcomes[1].job.id == "d1"
    assert len(repo.list_all()) == 1


def test_bulk_upsert_empty_is_noop(repo):
    assert repo.bulk_upsert([]) == []


def test_bulk_upsert_in_memory_parity():
    mem = InMemoryJobsRepository()
    mem.upsert(_job("a", source_id="n1", url="https://e.com/1"))
    outcomes = mem.bulk_upsert(
        [
            _job("y1", source_id="n1", url="https://e.com/1", salary_range="$150k"),
            _job("y2", source_id="n2", url="https://e.com/2"),
        ]
    )
    assert [o.result for o in outcomes] == [UpsertResult.UPDATED, UpsertResult.INSERTED]
    assert outcomes[0].job.id == "a"


def test_list_filtered_pushes_predicates_to_sql(repo):
    from hiresense.ingestion.domain import JobListCriteria

    repo.upsert(_job("a", source_id="n1", url="https://e.com/1", company="Acme"))
    repo.upsert(_job("b", source_id="n2", url="https://e.com/2", company="Beta", source="other"))
    repo.upsert(_job("c", source_id="n3", url="https://e.com/3", company="Acme"))
    repo.mark_closed(["c"])

    open_jobs = repo.list_filtered(JobListCriteria())
    assert {j.id for j in open_jobs} == {"a", "b"}

    closed_included = repo.list_filtered(JobListCriteria(include_closed=True))
    assert {j.id for j in closed_included} == {"a", "b", "c"}

    by_source = repo.list_filtered(JobListCriteria(source="other"))
    assert [j.id for j in by_source] == ["b"]

    by_company = repo.list_filtered(JobListCriteria(company="  ACME "))
    assert {j.id for j in by_company} == {"a"}


def test_list_filtered_in_memory_parity():
    from hiresense.ingestion.domain import JobListCriteria

    mem = InMemoryJobsRepository()
    mem.upsert(_job("a", source_id="n1", url="https://e.com/1", company="Acme"))
    mem.upsert(_job("b", source_id="n2", url="https://e.com/2", company="Beta", source="other"))
    mem.mark_closed(["a"])

    assert [j.id for j in mem.list_filtered(JobListCriteria())] == ["b"]
    assert {j.id for j in mem.list_filtered(JobListCriteria(include_closed=True))} == {"a", "b"}
    assert [j.id for j in mem.list_filtered(JobListCriteria(company="beta"))] == ["b"]


def test_bump_missed_and_close_persists_per_row(repo):
    from hiresense.ingestion.domain.identity import identity_key

    seen_job = _job("a", source_id="n1", url="https://e.com/1")
    gone_job = _job("b", source_id="n2", url="https://e.com/2")
    repo.upsert(seen_job)
    repo.upsert(gone_job)

    # Only seen_job is present in this fetch; threshold 1 closes the missing one immediately.
    closed = repo.bump_missed_and_close("remotive", {identity_key(seen_job)}, threshold=1)

    by_sid = {j.source_id: j for j in repo.list_all()}
    assert by_sid["n2"].id in closed
    assert by_sid["n2"].status == "closed"  # missing -> closed
    assert by_sid["n1"].status == "open"  # seen -> stays open


def test_find_open_stale_prioritizes_unchecked_and_caps(repo):
    for i in range(3):
        repo.upsert(_job(str(i), source_id=f"n{i}", url=f"https://e.com/{i}"))
    assert len(repo.find_open_stale(["remotive"], limit=2)) == 2  # cap respected
    repo.mark_checked([j.id for j in repo.list_all()])
    repo.upsert(_job("new", source_id="nnew", url="https://e.com/new"))  # last_checked None
    stale = repo.find_open_stale(["remotive"], limit=1)
    assert len(stale) == 1 and stale[0].source_id == "nnew"  # NULLS FIRST


def test_find_open_stale_excludes_closed_and_other_sources(repo):
    repo.upsert(_job("a", source_id="n1", url="https://e.com/1"))  # remotive
    repo.upsert(_job("b", source="other", source_id="n2", url="https://e.com/2"))
    a_id = next(j.id for j in repo.list_all() if j.source == "remotive")
    repo.mark_closed([a_id])
    assert repo.find_open_stale(["remotive"], 5) == []  # closed excluded
    assert len(repo.find_open_stale(["other"], 5)) == 1  # different source, open


def test_find_open_stale_in_memory_parity():
    mem = InMemoryJobsRepository()
    mem.upsert(_job("a", source_id="n1", url="https://e.com/1"))
    mem.upsert(_job("b", source_id="n2", url="https://e.com/2"))
    assert len(mem.find_open_stale(["remotive"], 5)) == 2
    mem.mark_closed([mem.list_all()[0].id])
    assert len(mem.find_open_stale(["remotive"], 5)) == 1


def test_close_expired_closes_only_past_expiry(repo):
    now = datetime(2026, 7, 4, tzinfo=timezone.utc)
    repo.upsert(
        _job("exp", source_id="n1", url="https://e.com/1", expiry_date=now - timedelta(days=1))
    )
    repo.upsert(
        _job("live", source_id="n2", url="https://e.com/2", expiry_date=now + timedelta(days=1))
    )
    repo.upsert(_job("noexp", source_id="n3", url="https://e.com/3"))  # expiry None

    closed = repo.close_expired(now)

    assert closed == ["exp"]
    statuses = {j.source_id: j.status for j in repo.list_all()}
    assert statuses["n1"] == "closed"  # past expiry → closed
    assert statuses["n2"] == "open"  # future expiry → open
    assert statuses["n3"] == "open"  # no expiry → open


def test_close_expired_in_memory_parity():
    now = datetime(2026, 7, 4, tzinfo=timezone.utc)
    mem = InMemoryJobsRepository()
    mem.upsert(
        _job("exp", source_id="n1", url="https://e.com/1", expiry_date=now - timedelta(days=1))
    )
    mem.upsert(
        _job("live", source_id="n2", url="https://e.com/2", expiry_date=now + timedelta(days=1))
    )

    assert mem.close_expired(now) == ["exp"]
    statuses = {j.source_id: j.status for j in mem.list_all()}
    assert statuses["n1"] == "closed"
    assert statuses["n2"] == "open"


@pytest.mark.asyncio
async def test_prune_evicts_pruned_vectors_from_index() -> None:
    """#19 item 2: age-pruned jobs are removed from the vector store too."""
    from datetime import datetime, timezone

    repo = InMemoryJobsRepository()
    job = _job("a", source_id="n1", url="https://e.com/1")
    repo.upsert(job)
    repo._fetched_at[job.id] = datetime(2000, 1, 1, tzinfo=timezone.utc)  # backdate

    class _FakeIndexer:
        def __init__(self) -> None:
            self.removed: list[list[str]] = []

        async def index(self, jobs):
            return 0

        async def remove(self, ids):
            self.removed.append(list(ids))

    idx = _FakeIndexer()
    orch = IngestionOrchestrator(
        sources=[],
        normalizers={},
        event_bus=_NoopBus(),
        repository=repo,
        retention_days=1,
        indexer=idx,
        cooldown_seconds=0,
    )
    await orch._prune_expired()

    assert repo.list_all() == []
    assert idx.removed == [[job.id]]


def test_application_fields_round_trip_through_sql(repo):
    from hiresense.ingestion.domain.application_method import ApplicationMethod

    repo.upsert(
        _job(
            "ats",
            url="https://boards.greenhouse.io/acme/jobs/1",
            apply_url="https://boards.greenhouse.io/acme/jobs/1",
            application_method=ApplicationMethod.ATS_FORM,
            ats_type="greenhouse",
        )
    )

    stored = repo.get_by_id("ats")
    assert stored is not None
    assert stored.application_method == ApplicationMethod.ATS_FORM
    assert stored.ats_type == "greenhouse"
    assert stored.apply_url == "https://boards.greenhouse.io/acme/jobs/1"


def test_application_method_defaults_to_unknown(repo):
    from hiresense.ingestion.domain.application_method import ApplicationMethod

    repo.upsert(_job("plain", url="https://e.com/plain"))

    stored = repo.get_by_id("plain")
    assert stored is not None
    assert stored.application_method == ApplicationMethod.UNKNOWN
    assert stored.apply_url is None
    assert stored.ats_type is None


# --- list_since: parity between the two implementations -----------------------
# AutoHuntService drives its whole digest off list_since, but the method existed
# only on JobsRepository — not on the port, not on the in-memory double — so
# substituting the double raised AttributeError. These tests pin the behaviour
# the port now declares, on both sides.


def test_list_since_returns_only_jobs_fetched_at_or_after_cutoff(repo):
    before = datetime.now(timezone.utc) - timedelta(hours=1)
    repo.upsert(_job(str(uuid.uuid4()), url="https://x/recent"))

    assert [j.url for j in repo.list_since(before)] == ["https://x/recent"]
    assert repo.list_since(datetime.now(timezone.utc) + timedelta(hours=1)) == []


def test_list_since_filters_by_status_on_both_implementations(repo):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)

    for impl in (repo, InMemoryJobsRepository()):
        open_job = _make_job(url="https://x/open")
        closed_job = _make_job(url="https://x/closed")
        impl.upsert(open_job)
        impl.upsert(closed_job)
        impl.mark_closed([closed_job.id])

        assert [j.url for j in impl.list_since(cutoff)] == ["https://x/open"]
        assert [j.url for j in impl.list_since(cutoff, status="closed")] == ["https://x/closed"]


@pytest.mark.parametrize("in_memory", [False, True])
def test_upsert_corrects_the_posted_date_of_an_unchanged_job(repo, in_memory):
    store = InMemoryJobsRepository() if in_memory else repo
    store.upsert(_job("a", posted_date=datetime(2026, 12, 10, tzinfo=timezone.utc)))

    result = store.upsert(_job("a", posted_date=datetime(2025, 2, 10, tzinfo=timezone.utc)))
    store.upsert(_job("a", posted_date=None))

    assert result == UpsertResult.UNCHANGED
    assert store.list_all()[0].posted_date.date().isoformat() == "2025-02-10"


@pytest.mark.parametrize("in_memory", [False, True])
def test_list_filtered_age_limit_keeps_undated_jobs(repo, in_memory):
    store = InMemoryJobsRepository() if in_memory else repo
    for job_id, posted in {
        "old": datetime(2026, 2, 1, tzinfo=timezone.utc),
        "new": datetime(2026, 12, 1, tzinfo=timezone.utc),
        "undated": None,
    }.items():
        store.upsert(_job(job_id, source_id=job_id, posted_date=posted))

    found = store.list_filtered(
        JobListCriteria(oldest_posted=datetime(2026, 10, 1, tzinfo=timezone.utc))
    )

    assert {job.id for job in found} == {"new", "undated"}


@pytest.mark.parametrize("in_memory", [False, True])
def test_upsert_refreshes_board_facts_of_an_unchanged_job(repo, in_memory):
    store = InMemoryJobsRepository() if in_memory else repo
    store.upsert(_job("a"))

    result = store.upsert(_job("a", source_metadata={"applicants": 12}))
    store.upsert(_job("a"))

    assert result == UpsertResult.UNCHANGED
    assert store.list_all()[0].source_metadata == {"applicants": 12}


@pytest.mark.parametrize("in_memory", [False, True])
def test_upsert_follows_a_posting_whose_link_moved(repo, in_memory):
    """Same identity and content, new link: keeping the old one strands the user."""
    target = InMemoryJobsRepository() if in_memory else repo
    old = _make_job(url="https://x/old").model_copy(update={"source_id": "group-1"})
    moved = old.model_copy(
        update={
            "id": str(uuid.uuid4()),
            "url": "https://jobs.lever.co/acme/new",
            "apply_url": "https://jobs.lever.co/acme/new",
            "application_method": ApplicationMethod.ATS_FORM,
            "ats_type": "lever",
        }
    )
    target.upsert(old)

    assert target.upsert(moved) == UpsertResult.UNCHANGED

    (stored,) = target.list_all()
    assert stored.id == old.id
    assert stored.url == stored.apply_url == "https://jobs.lever.co/acme/new"
    assert stored.application_method == ApplicationMethod.ATS_FORM
    assert stored.ats_type == "lever"


def test_reingesting_a_renewed_job_moves_its_expiry(repo):
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    repo.upsert(_job("a", source_id="n1", expiry_date=now - timedelta(days=1)))
    repo.upsert(_job("b", source_id="n1", expiry_date=now + timedelta(days=30)))

    assert repo.close_expired(now) == []


def test_reingesting_without_an_expiry_keeps_the_stored_one(repo):
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    repo.upsert(_job("a", source_id="n1", expiry_date=now - timedelta(days=1)))
    repo.upsert(_job("b", source_id="n1"))

    assert repo.close_expired(now) == ["a"]
