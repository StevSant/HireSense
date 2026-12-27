from pydantic import BaseModel


class PitchIssue(BaseModel):
    """One thing to change, tied to words the speaker actually said."""

    quote: str
    problem: str
    fix: str
