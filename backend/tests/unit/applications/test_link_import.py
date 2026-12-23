from __future__ import annotations

import uuid
from types import SimpleNamespace

import httpx
import pytest

from hiresense.applications.domain.link_import_service import LinkImportService, canonical_url
from hiresense.applications.infrastructure import PostingPageFetcher
from hiresense.shared.kernel.exceptions import ValidationError

GOOD_PAGE = (
    '<script type="application/ld+json">{"@type":"JobPosting","title":"Dev",'
    '"hiringOrganization":"Acme","description":"Build"}</script>'
)


def _service(html: str, apps=()) -> tuple[LinkImportService, list[str]]:
    fetched: list[str] = []

    async def fetch(url: str) -> str:
        fetched.append(url)
        return html

    tracking = SimpleNamespace(list=lambda: list(apps))
    return LinkImportService(pages=SimpleNamespace(fetch=fetch), tracking_service=tracking), fetched


@pytest.mark.asyncio
async def test_returns_draft():
    service, _ = _service(GOOD_PAGE)
    draft = await service.draft_from_url(" https://x.example/1 ")
    assert (draft.url, draft.title, draft.company) == ("https://x.example/1", "Dev", "Acme")


@pytest.mark.asyncio
async def test_already_tracked_link_is_reported_without_fetching():
    app = SimpleNamespace(
        id=uuid.uuid4(), url="https://www.x.example/1/?utm_source=a", title="Dev", company="Acme"
    )
    service, fetched = _service(GOOD_PAGE, [SimpleNamespace(url=None), app])
    draft = await service.draft_from_url("https://x.example/1#apply")
    assert draft.existing_application_id == app.id
    assert fetched == []


@pytest.mark.asyncio
async def test_login_wall_is_explained():
    service, _ = _service("<title>Sign in</title><body>Log in</body>")
    with pytest.raises(ValidationError, match="Paste the description"):
        await service.draft_from_url("https://x.example/1")


@pytest.mark.asyncio
async def test_malformed_stored_link_does_not_break_other_imports():
    app = SimpleNamespace(id=uuid.uuid4(), url="http://[broken", title="Dev", company="Acme")
    service, _ = _service(GOOD_PAGE, [app])
    draft = await service.draft_from_url("https://x.example/1")
    assert draft.existing_application_id is None


def test_canonical_url_keeps_parameters_that_identify_the_job():
    base = "https://x.example/jobs"
    assert canonical_url(f"{base}?id=1") != canonical_url(f"{base}?id=2")
    assert canonical_url(f"{base}?b=2&a=1&trk=z") == canonical_url(f"{base}?a=1&b=2")


def _fetcher(handler, *, guard=lambda url: True, max_bytes=1000) -> PostingPageFetcher:
    return PostingPageFetcher(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        user_agent="test",
        max_bytes=max_bytes,
        timeout_seconds=5,
        url_guard=guard,
    )


@pytest.mark.asyncio
async def test_redirect_to_internal_address_is_refused_before_it_is_requested():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})

    fetcher = _fetcher(handler, guard=lambda url: "169.254" not in url)
    with pytest.raises(ValidationError, match="public web address"):
        await fetcher.fetch("https://ok.example/")
    assert requested == ["https://ok.example/"]


@pytest.mark.asyncio
async def test_default_guard_refuses_loopback():
    fetcher = PostingPageFetcher(http_client=None, user_agent="", max_bytes=10, timeout_seconds=5)
    with pytest.raises(ValidationError, match="public web address"):
        await fetcher.fetch("http://127.0.0.1:8000/admin")


@pytest.mark.asyncio
async def test_malformed_link_is_refused_with_a_readable_message():
    fetcher = PostingPageFetcher(http_client=None, user_agent="", max_bytes=10, timeout_seconds=5)
    with pytest.raises(ValidationError, match="public web address"):
        await fetcher.fetch("http://[broken")


@pytest.mark.asyncio
async def test_follows_relative_redirects_and_caps_body():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/a":
            return httpx.Response(301, headers={"location": "/b"})
        return httpx.Response(200, html="x" * 5000)

    assert len(await _fetcher(handler).fetch("https://ok.example/a")) == 1000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(404), "no longer exists"),
        (httpx.Response(403), "refused"),
        (httpx.Response(200, json={}), "isn't a web page"),
        (httpx.Response(302, headers={"location": "/loop"}), "too many times"),
        (httpx.Response(302, headers={"location": "http://[broken"}), "invalid address"),
    ],
)
async def test_unusable_responses_have_readable_messages(response, message):
    with pytest.raises(ValidationError, match=message):
        await _fetcher(lambda request: response).fetch("https://ok.example/")


@pytest.mark.asyncio
async def test_transport_errors_have_a_readable_message():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    with pytest.raises(ValidationError, match="Couldn't reach"):
        await _fetcher(handler).fetch("https://ok.example/")
