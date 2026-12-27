from pydantic import BaseModel, Field


class PitchAnswerFeedback(BaseModel):
    """Feedback on one spoken answer to a follow-up question."""

    verdict: str
    what_worked: list[str] = Field(default_factory=list)
    what_to_change: list[str] = Field(default_factory=list)
    follow_up_question: str = ""
