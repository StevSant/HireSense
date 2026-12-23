from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from hiresense.shared.kernel import Page, PageParams, get_page_params, make_page_params


def _app(dependency, settings: object | None = None) -> FastAPI:
    app = FastAPI()
    if settings is not None:
        app.state.settings = settings

    @app.get("/rows")
    def rows(page: PageParams = Depends(dependency)) -> dict:
        return page.model_dump()

    return app


@pytest.mark.parametrize(
    ("total", "limit", "expected"),
    [(0, 10, 0), (1, 10, 1), (10, 10, 1), (11, 10, 2), (500, 100, 5)],
)
def test_total_pages_is_derived_from_total_and_limit(total: int, limit: int, expected: int):
    page = Page[int](items=[], total=total, limit=limit, offset=0)

    assert page.total_pages == expected


def test_page_serializes_the_envelope_with_total_pages():
    page = Page[str].of(["a", "b"], total=5, params=PageParams(limit=2, offset=2))

    assert page.model_dump() == {
        "items": ["a", "b"],
        "total": 5,
        "limit": 2,
        "offset": 2,
        "total_pages": 3,
    }


def test_page_rejects_a_negative_total_or_zero_limit():
    with pytest.raises(ValidationError):
        Page[int](items=[], total=-1, limit=10, offset=0)
    with pytest.raises(ValidationError):
        Page[int](items=[], total=0, limit=0, offset=0)


def test_stock_dependency_reads_default_and_maximum_from_settings():
    settings = SimpleNamespace(default_page_size=7, max_page_size=9)
    client = TestClient(_app(get_page_params, settings))

    assert client.get("/rows").json() == {"limit": 7, "offset": 0}
    assert client.get("/rows", params={"limit": 50, "offset": 3}).json() == {
        "limit": 9,
        "offset": 3,
    }
    assert client.get("/rows", params={"limit": 4}).json() == {"limit": 4, "offset": 0}


def test_stock_dependency_falls_back_without_settings():
    client = TestClient(_app(get_page_params))

    assert client.get("/rows").json()["limit"] == 100
    assert client.get("/rows", params={"limit": 10_000}).json()["limit"] == 500


def test_custom_settings_names_and_fixed_windows():
    custom = make_page_params(default_setting="a_default", maximum_setting="a_max")
    settings = SimpleNamespace(a_default=3, a_max=6)
    assert TestClient(_app(custom, settings)).get("/rows").json()["limit"] == 3

    fixed = make_page_params(
        default_setting=None, maximum_setting=None, fallback_default=20, fallback_maximum=100
    )
    client = TestClient(_app(fixed, settings))
    assert client.get("/rows").json()["limit"] == 20
    assert client.get("/rows", params={"limit": 101}).json()["limit"] == 100


def test_invalid_limit_or_offset_is_rejected():
    client = TestClient(_app(get_page_params))

    assert client.get("/rows", params={"limit": 0}).status_code == 422
    assert client.get("/rows", params={"offset": -1}).status_code == 422
