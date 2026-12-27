from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hiresense.cover_letter_templates.api import router
from hiresense.identity.api.dependencies import require_auth


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.state.settings = SimpleNamespace(max_upload_bytes=200)
    app.include_router(router)
    app.dependency_overrides[require_auth] = lambda: {"sub": "test"}
    return TestClient(app)


def test_import_returns_the_letter_parts_without_saving(client: TestClient) -> None:
    tex = "Dear Team,\n\nI build things.\n\nSincerely,\nAlex"

    response = client.post(
        "/cover-letter-templates/import", files={"file": ("Letter.TEX", tex.encode())}
    )

    assert response.status_code == 200
    assert response.json() == {
        "opening": "Dear Team,",
        "body": "I build things.",
        "signature": "Sincerely,\nAlex",
    }


def test_import_rejects_unsupported_and_oversized_files(client: TestClient) -> None:
    url = "/cover-letter-templates/import"

    assert client.post(url, files={"file": ("a.docx", b"x")}).status_code == 400
    assert client.post(url, files={"file": ("a.tex", b"x" * 201)}).status_code == 413
