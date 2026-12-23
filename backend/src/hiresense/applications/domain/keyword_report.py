from __future__ import annotations

from pydantic import BaseModel


class PostingKeyword(BaseModel):
    keyword: str
    # Times the posting mentions it — a rough proxy for how much it matters.
    mentions: int


class KeywordReport(BaseModel):
    """How much of a posting's vocabulary the CV about to be sent contains."""

    # False: no tailored CV yet, so the base CV was checked.
    tailored: bool
    cv_language: str
    # None when the posting names no recognisable keyword.
    coverage: float | None
    present: list[PostingKeyword]
    # In the base CV (or profile skills) but lost from the tailored one.
    recoverable: list[PostingKeyword]
    # Nowhere in the candidate's material: a genuine gap, not a wording issue.
    missing: list[PostingKeyword]
    warnings: list[str]
