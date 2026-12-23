from __future__ import annotations

import uuid as uuid_mod
from typing import Any, Protocol

from hiresense.agenda.domain.interview_round import InterviewRound


class InterviewRoundRepositoryPort(Protocol):
    def add(self, interview: InterviewRound) -> InterviewRound: ...

    def get(self, round_id: uuid_mod.UUID) -> InterviewRound | None: ...

    def list_all(self) -> list[InterviewRound]: ...

    def list_for(self, application_id: uuid_mod.UUID) -> list[InterviewRound]: ...

    def update(self, round_id: uuid_mod.UUID, changes: dict[str, Any]) -> InterviewRound | None: ...

    def delete(self, round_id: uuid_mod.UUID) -> bool: ...
