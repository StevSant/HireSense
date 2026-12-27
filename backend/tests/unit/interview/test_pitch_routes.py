import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hiresense.identity.api.dependencies import enforce_expensive_rate_limit, require_auth
from hiresense.interview.api import get_pitch_coach_service, pitch_router
from hiresense.interview.domain import PitchAnswerFeedback, PitchReview


class _FakeCoach:
    async def review(self, *, transcript, target_seconds, feedback_received=None):  # noqa: ARG002
        return PitchReview(
            word_count=len(transcript.split()),
            estimated_seconds=10,
            target_seconds=target_seconds,
            first_impression="Good",
        )

    async def review_answer(self, *, question, answer, transcript=None):  # noqa: ARG002
        return PitchAnswerFeedback(verdict=f"On {question}")


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(pitch_router)
    app.dependency_overrides[require_auth] = lambda: "user"
    app.dependency_overrides[enforce_expensive_rate_limit] = lambda: None
    app.dependency_overrides[get_pitch_coach_service] = _FakeCoach
    return TestClient(app)


def test_review_defaults_to_a_three_minute_target(client: TestClient) -> None:
    response = client.post("/interview/pitch/review", json={"transcript": "hello " * 20})

    assert response.status_code == 200
    assert response.json()["target_seconds"] == 180


def test_review_rejects_a_transcript_too_short_to_judge(client: TestClient) -> None:
    assert client.post("/interview/pitch/review", json={"transcript": "hi"}).status_code == 422


def test_answer_feedback(client: TestClient) -> None:
    response = client.post("/interview/pitch/answer", json={"question": "Q", "answer": "A"})

    assert response.json()["verdict"] == "On Q"


def test_every_route_requires_authentication() -> None:
    assert pitch_router.routes
    for route in pitch_router.routes:
        assert any(dep.call is require_auth for dep in route.dependant.dependencies)
