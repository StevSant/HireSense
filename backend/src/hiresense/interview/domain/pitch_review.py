from pydantic import BaseModel, Field

from hiresense.interview.domain.pitch_issue import PitchIssue


class PitchReview(BaseModel):
    """Feedback on a recorded project walkthrough."""

    word_count: int
    estimated_seconds: int
    target_seconds: int
    first_impression: str
    strengths: list[str] = Field(default_factory=list)
    issues: list[PitchIssue] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    suggested_script: str = ""
    likely_questions: list[str] = Field(default_factory=list)
