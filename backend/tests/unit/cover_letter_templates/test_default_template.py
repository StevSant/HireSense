from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.cover_letter_templates.domain import CoverLetterTemplateService
from hiresense.cover_letter_templates.infrastructure import (
    CoverLetterTemplateOrm,
    CoverLetterTemplateRepository,
)


@pytest.fixture
def service() -> CoverLetterTemplateService:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    CoverLetterTemplateOrm.__table__.create(engine)
    return CoverLetterTemplateService(CoverLetterTemplateRepository(sessionmaker(engine)))


def test_a_new_default_replaces_only_the_default_of_its_language(service) -> None:
    first = service.create(name="First", is_default=True)
    spanish = service.create(name="Carta", language="es", is_default=True)
    second = service.create(name="Second", is_default=True)

    assert service.get_default("en").id == second.id
    assert service.get_default("es").id == spanish.id
    assert service.get(first.id).is_default is False


def test_an_update_can_set_and_clear_the_default(service) -> None:
    first = service.create(name="First", is_default=True)
    second = service.create(name="Second")

    service.update(second.id, {"is_default": True})
    assert service.get_default("en").id == second.id
    assert service.get(first.id).is_default is False

    service.update(second.id, {"is_default": False})
    assert service.get_default("en") is None


def test_moving_a_default_to_another_language_replaces_that_default(service) -> None:
    english = service.create(name="English", is_default=True)
    spanish = service.create(name="Carta", language="es", is_default=True)

    service.update(english.id, {"language": "es"})

    assert service.get_default("es").id == english.id
    assert service.get(spanish.id).is_default is False


def test_deleting_the_default_leaves_none(service) -> None:
    template = service.create(name="First", is_default=True)

    service.delete(template.id)

    assert service.get_default("en") is None
