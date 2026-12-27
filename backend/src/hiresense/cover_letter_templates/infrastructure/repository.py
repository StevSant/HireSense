from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from hiresense.cover_letter_templates.domain.models import CoverLetterTemplate
from hiresense.cover_letter_templates.infrastructure.orm import CoverLetterTemplateOrm
from hiresense.shared.infrastructure import SqlRepository


def _to_domain(row: CoverLetterTemplateOrm) -> CoverLetterTemplate:
    return CoverLetterTemplate(
        id=row.id,
        name=row.name,
        tone=row.tone,
        language=row.language,
        opening=row.opening,
        body=row.body,
        signature=row.signature,
        is_default=row.is_default,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class CoverLetterTemplateRepository(SqlRepository):
    def list_all(self, *, limit: int | None = None, offset: int = 0) -> list[CoverLetterTemplate]:
        stmt = (
            select(CoverLetterTemplateOrm)
            .order_by(CoverLetterTemplateOrm.updated_at.desc(), CoverLetterTemplateOrm.id)
            .limit(limit)
            .offset(offset)
        )
        return self._select_all(stmt, _to_domain)

    def count(self) -> int:
        return self._count(select(CoverLetterTemplateOrm))

    def get(self, id: uuid.UUID) -> CoverLetterTemplate | None:
        return self._get_by_pk(CoverLetterTemplateOrm, id, _to_domain)

    def get_default(self, language: str) -> CoverLetterTemplate | None:
        stmt = select(CoverLetterTemplateOrm).where(
            CoverLetterTemplateOrm.language == language, CoverLetterTemplateOrm.is_default
        )
        return self._select_one(stmt, _to_domain)

    def create(
        self,
        *,
        name: str,
        tone: str,
        language: str,
        opening: str,
        body: str,
        signature: str,
        is_default: bool,
    ) -> CoverLetterTemplate:
        row = CoverLetterTemplateOrm(
            name=name,
            tone=tone,
            language=language,
            opening=opening,
            body=body,
            signature=signature,
            is_default=is_default,
        )
        return self._save(row)

    def update(self, id: uuid.UUID, fields: dict[str, Any]) -> CoverLetterTemplate | None:
        with self._session_factory() as session:
            row = session.get(CoverLetterTemplateOrm, id)
            if row is None:
                return None
            for key, value in fields.items():
                if hasattr(CoverLetterTemplateOrm, key):
                    setattr(row, key, value)
            return self._commit(session, row)

    def _save(self, row: CoverLetterTemplateOrm) -> CoverLetterTemplate:
        with self._session_factory() as session:
            session.add(row)
            return self._commit(session, row)

    @staticmethod
    def _commit(session: Session, row: CoverLetterTemplateOrm) -> CoverLetterTemplate:
        """Commit `row`, keeping at most one default per language."""
        session.flush()
        if row.is_default:
            session.execute(
                update(CoverLetterTemplateOrm)
                .where(
                    CoverLetterTemplateOrm.language == row.language,
                    CoverLetterTemplateOrm.id != row.id,
                    CoverLetterTemplateOrm.is_default,
                )
                # Losing the default is not an edit: keep the old timestamp.
                .values(is_default=False, updated_at=CoverLetterTemplateOrm.updated_at)
            )
        session.commit()
        session.refresh(row)
        return _to_domain(row)

    def delete(self, id: uuid.UUID) -> bool:
        return self._delete_by_pk(CoverLetterTemplateOrm, id)
