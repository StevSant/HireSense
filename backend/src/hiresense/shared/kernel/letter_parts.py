from __future__ import annotations

from pydantic import BaseModel


class LetterParts(BaseModel):
    """A cover letter separated into greeting, body and sign-off."""

    opening: str = ""
    body: str = ""
    signature: str = ""
