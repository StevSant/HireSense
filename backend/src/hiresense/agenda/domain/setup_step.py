from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class SetupStep(BaseModel):
    """One getting-started step and whether the candidate has done it."""

    key: Literal["profile", "jobs", "application"]
    done: bool
