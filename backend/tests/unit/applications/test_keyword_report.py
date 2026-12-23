from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from hiresense.applications.domain.keyword_report_service import (
    KeywordReportService,
    count_mentions,
    tex_to_text,
)
from hiresense.shared.kernel.exceptions import NotFoundError

BASE_TEX = r"""\documentclass{article} % Rust in a comment
\begin{document}
\cvcontact{ana@example.com}{+593 99 123 4567}
\cvskill{Python} \textbf{C\#}, Postgres, Docker
\end{document}"""


def _build(*, required=(), description="", tailored=None, base=BASE_TEX, skills=()):
    repo = SimpleNamespace(
        get_snapshot=lambda _: SimpleNamespace(
            description=description, required_skills=list(required)
        ),
        get_latest_optimization=lambda _: (
            SimpleNamespace(optimized_tex=tailored, cv_language="es") if tailored else None
        ),
    )
    profile = SimpleNamespace(raw_tex=base, skills=list(skills)) if base else None
    service = KeywordReportService(
        repository=repo,
        tracking_service=SimpleNamespace(get=lambda _: object()),
        profile_service=SimpleNamespace(get_for_language=lambda _: profile),
    )
    return service.build(uuid.uuid4(), language="en")


def _names(keywords) -> list[str]:
    return [k.keyword for k in keywords]


@pytest.mark.parametrize(
    ("keyword", "text", "expected"),
    [
        ("java", "JavaScript and Java.", 1),
        ("c++", "C++ or c++17", 1),
        ("c#", "C#, F#", 1),
        (".net", "Uses .NET daily", 1),
        ("postgresql", "Postgres, PostgreSQL", 2),
        ("react", "React.js then ReactJS", 2),
        ("go", "go to market with Go", 1),
        ("machine learning", "machine-learning and ML", 2),
    ],
)
def test_count_mentions(keyword, text, expected):
    assert count_mentions(keyword, text) == expected


def test_tex_to_text_keeps_macro_arguments_and_drops_comments():
    text = tex_to_text(BASE_TEX)
    assert "Python" in text and "C#" in text
    assert "Rust" not in text and "article" not in text


def test_base_cv_split_into_present_and_missing():
    report = _build(
        required=["Python", "PostgreSQL", "Kubernetes", "Kafka"],
        description="Kafka, Kafka and Kubernetes with Python",
    )
    assert _names(report.present) == ["postgresql", "python"]
    assert _names(report.missing) == ["kafka", "kubernetes"]  # most-mentioned first
    assert (report.coverage, report.tailored, report.warnings) == (0.5, False, [])


def test_keyword_lost_while_tailoring_is_recoverable_not_missing():
    tailored = r"\begin{document}Python only\end{document}"
    report = _build(
        required=["python", "docker", "terraform", "rust"], tailored=tailored, skills=["Terraform"]
    )
    assert _names(report.present) == ["python"]
    assert _names(report.recoverable) == ["docker", "terraform"]
    assert _names(report.missing) == ["rust"]
    assert (report.tailored, report.cv_language, len(report.warnings)) == (True, "es", 2)


def test_without_extracted_skills_the_vocabulary_is_used():
    report = _build(description="We use Python and Terraform. You will go the extra mile.")
    assert _names(report.present) == ["python"]
    assert _names(report.missing) == ["terraform"]


def test_no_keywords_means_no_coverage_figure():
    assert _build(description="A nice job").coverage is None


def test_no_cv_is_an_explained_404():
    with pytest.raises(NotFoundError, match="Upload your CV"):
        _build(base=None)
