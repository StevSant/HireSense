from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class PostingDraft(BaseModel):
    """Fields read from a posting's page, for the candidate to review.

    Blank means "the page did not say" — nothing here is guessed.
    """

    url: str
    title: str = ""
    company: str = ""
    description: str = ""
    location: str | None = None
    remote_modality: Literal["remote"] | None = None
    salary_range: str | None = None
    source: str | None = None
    posted_date: datetime | None = None
    # Set when this link is already in the pipeline.
    existing_application_id: uuid.UUID | None = None
