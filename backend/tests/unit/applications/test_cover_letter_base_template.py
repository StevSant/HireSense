from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from hiresense.applications.domain.apply_service import ApplyService
from hiresense.applications.domain.cover_letter_generator import CoverLetterGenerator
from hiresense.applications.domain.models import ApplicationJobSnapshot, JobSnapshotSource
from hiresense.shared.kernel.exceptions import NotFoundError
from tests.unit.applications.test_cover_letter_citation import (
    _COMMON_KWARGS,
    FakeLLM,
    FakeProfile,
    FakeRepo,
    FakeTrackingService,
)


class FakeTemplates:
    def __init__(self, *templates) -> None:
        self._templates = templates

    def get(self, template_id):
        return next((t for t in self._templates if t.id == template_id), None)

    def get_default(self, language):
        return next((t for t in self._templates if t.is_default and t.language == language), None)


class FakeProfiles:
    def get_for_language(self, language: str):
        profile = FakeProfile()
        profile.raw_tex = r"\documentclass{article}\begin{document}Built WIDGETS\end{document}"
        return profile


def _template(body: str, *, is_default: bool = False, language: str = "en"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        opening="Dear Hiring Manager,",
        body=body,
        signature="Sincerely,\nAlex",
        language=language,
        is_default=is_default,
    )


def _service(*templates) -> tuple[ApplyService, FakeLLM]:
    llm = FakeLLM()
    snapshot = ApplicationJobSnapshot(
        application_id=uuid.uuid4(),
        description="Backend work.",
        required_skills=["python"],
        source=JobSnapshotSource.MANUAL.value,
    )
    service = ApplyService(
        repository=FakeRepo(snapshot=snapshot),
        cover_letter_generator=CoverLetterGenerator(llm=llm),
        latex_compiler=None,  # type: ignore[arg-type]
        profile_service=FakeProfiles(),
        tracking_service=FakeTrackingService(),
        cover_letter_templates=FakeTemplates(*templates),
    )
    return service, llm


@pytest.mark.asyncio
async def test_generator_personalizes_the_base_letter() -> None:
    llm = FakeLLM()

    await CoverLetterGenerator(llm=llm).generate(
        **_COMMON_KWARGS, base_letter="I like {title} work at {company}. Set {x: 1}."
    )

    assert "I like Software Engineer work at Acme. Set {x: 1}." in llm.last_prompt
    assert "Keep the candidate's voice" in llm.last_prompt
    assert "3-4 paragraphs" not in llm.last_prompt


@pytest.mark.asyncio
async def test_generator_places_the_portfolio_before_the_base_letter_constraints() -> None:
    llm = FakeLLM()

    await CoverLetterGenerator(llm=llm).generate(
        **_COMMON_KWARGS,
        base_letter="Constraints:\nnone",
        portfolio_section="Portfolio: https://example.com",
    )

    assert llm.last_prompt.rindex("verbatim exactly once.") > llm.last_prompt.index("none")


@pytest.mark.asyncio
async def test_generator_drops_a_greeting_and_signature_the_pdf_already_adds() -> None:
    llm = FakeLLM(response="Dear Hiring Team,\n\nI build things.\n\nSincerely,\nAlex")

    assert await CoverLetterGenerator(llm=llm).generate(**_COMMON_KWARGS) == "I build things."


@pytest.mark.asyncio
async def test_service_uses_the_default_of_the_cv_language() -> None:
    service, llm = _service(
        _template("English default.", is_default=True),
        _template("Carta base.", is_default=True, language="es"),
    )

    await service.generate_cover_letter(uuid.uuid4(), cv_language="es")

    assert "Carta base." in llm.last_prompt
    assert "English default." not in llm.last_prompt
    assert "Built WIDGETS" in llm.last_prompt
    assert "documentclass" not in llm.last_prompt
    assert "Dear Hiring Manager" not in llm.last_prompt


@pytest.mark.asyncio
async def test_an_explicit_template_wins_over_the_default() -> None:
    chosen = _template("Chosen letter.")
    service, llm = _service(_template("Default letter.", is_default=True), chosen)

    await service.generate_cover_letter(uuid.uuid4(), template_id=chosen.id)

    assert "Chosen letter." in llm.last_prompt
    assert "Default letter." not in llm.last_prompt


@pytest.mark.asyncio
async def test_opting_out_writes_from_scratch() -> None:
    service, llm = _service(_template("Default letter.", is_default=True))

    await service.generate_cover_letter(uuid.uuid4(), use_template=False)

    assert "Default letter." not in llm.last_prompt
    assert "3-4 paragraphs" in llm.last_prompt


@pytest.mark.asyncio
async def test_an_unknown_template_is_not_found() -> None:
    service, _ = _service()

    with pytest.raises(NotFoundError):
        await service.generate_cover_letter(uuid.uuid4(), template_id=uuid.uuid4())
