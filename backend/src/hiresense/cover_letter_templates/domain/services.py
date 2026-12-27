from __future__ import annotations

import uuid
from typing import Any

from hiresense.cover_letter_templates.domain.models import CoverLetterTemplate
from hiresense.cover_letter_templates.ports import CoverLetterTemplateRepositoryPort

_EDITABLE_FIELDS = ("name", "tone", "language", "opening", "body", "signature", "is_default")


class CoverLetterTemplateService:
    def __init__(self, repository: CoverLetterTemplateRepositoryPort) -> None:
        self._repo = repository

    def list(self, *, limit: int | None = None, offset: int = 0) -> list[CoverLetterTemplate]:
        return self._repo.list_all(limit=limit, offset=offset)

    def count(self) -> int:
        return self._repo.count()

    def get(self, template_id: uuid.UUID) -> CoverLetterTemplate | None:
        return self._repo.get(template_id)

    def get_default(self, language: str) -> CoverLetterTemplate | None:
        """The template letters in `language` start from, if one is set."""
        return self._repo.get_default(language)

    def create(
        self,
        *,
        name: str,
        tone: str = "professional",
        language: str = "en",
        opening: str = "",
        body: str = "",
        signature: str = "",
        is_default: bool = False,
    ) -> CoverLetterTemplate:
        if not name.strip():
            raise ValueError("name is required")
        return self._repo.create(
            name=name.strip(),
            tone=tone or "professional",
            language=language or "en",
            opening=opening,
            body=body,
            signature=signature,
            is_default=is_default,
        )

    def update(self, template_id: uuid.UUID, updates: dict[str, Any]) -> CoverLetterTemplate | None:
        sanitised: dict[str, Any] = {}
        for key in _EDITABLE_FIELDS:
            if key not in updates:
                continue
            value = updates[key]
            if value is None:
                continue
            if key == "name":
                stripped = value.strip()
                if not stripped:
                    raise ValueError("name cannot be blank")
                sanitised[key] = stripped
            else:
                sanitised[key] = value
        if not sanitised:
            return self.get(template_id)
        return self._repo.update(template_id, sanitised)

    def delete(self, template_id: uuid.UUID) -> bool:
        return self._repo.delete(template_id)
