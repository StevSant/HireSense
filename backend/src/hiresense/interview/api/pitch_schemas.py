from pydantic import BaseModel, Field


class PitchReviewRequest(BaseModel):
    transcript: str = Field(min_length=50, max_length=20000)
    target_seconds: int = Field(default=180, ge=30, le=300)
    feedback_received: str | None = Field(default=None, max_length=4000)


class PitchAnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=4000)
    transcript: str | None = Field(default=None, max_length=20000)
