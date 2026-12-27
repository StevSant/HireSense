import sys

import pytest

from hiresense.ingestion.domain.job_signals import read_job_signals, warm_job_signals
from hiresense.ingestion.domain.models import NormalizedJob


def _job() -> NormalizedJob:
    return NormalizedJob(
        id="warmed",
        title="Python Engineer",
        company="Acme",
        description="FastAPI",
        source="x",
        source_type="api",
        url="https://example.com/warmed",
    )


def test_a_warmed_posting_is_not_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    warm_job_signals(lambda: [_job()])

    def unexpected(_text: str) -> frozenset[str]:
        raise AssertionError("the posting was read again")

    module = sys.modules["hiresense.ingestion.domain.job_signals.read_job_signals"]
    monkeypatch.setattr(module, "find_skills", unexpected)

    assert "python" in {skill.lower() for skill in read_job_signals(_job()).title_skills}


def test_a_failing_list_does_not_raise() -> None:
    def unavailable() -> list[NormalizedJob]:
        raise RuntimeError("database is down")

    warm_job_signals(unavailable)
