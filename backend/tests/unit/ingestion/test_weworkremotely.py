from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from hiresense.ingestion.adapters import WeWorkRemotelyAdapter
from hiresense.ingestion.domain.can_apply_from import can_apply_from
from hiresense.ingestion.domain.models import NormalizedJob, RawJobListing
from hiresense.ingestion.domain.normalizers import WeWorkRemotelyNormalizer

MAIN = "https://wwr.test/remote-jobs.rss"
BACKEND = "https://wwr.test/categories/back-end.rss"
DEVOPS = "https://wwr.test/categories/devops.rss"


def _item(slug: str, *, campaign: str = "all", country: str = "", skills: str = "") -> str:
    url = f"https://weworkremotely.com/remote-jobs/{slug}"
    return f"""<item>
      <title>Acme: Backend Engineer</title><region>Anywhere in the World</region>
      <country>{country}</country><skills>{skills}</skills>
      <category>Back-End Programming</category><type>Full-Time</type>
      <description>Build APIs.</description>
      <pubDate>Wed, 30 Dec 2026 12:05:00 +0000</pubDate>
      <expires_at>Fri, 29 Jan 2027 12:05:00 +0000</expires_at>
      <guid>{url}</guid>
      <link>{url}?utm_source=rss&amp;utm_medium=feed&amp;utm_campaign={campaign}</link>
    </item>"""


def _feed(*items: str) -> str:
    return f'<rss version="2.0"><channel><title>WWR</title>{"".join(items)}</channel></rss>'


async def _fetch(responses: dict[str, httpx.Response]) -> list[RawJobListing]:
    transport = httpx.MockTransport(lambda request: responses[str(request.url)])
    async with httpx.AsyncClient(transport=transport) as client:
        main, *categories = responses
        return await WeWorkRemotelyAdapter(client, main, categories).fetch_jobs()


def _normalize(raw: RawJobListing) -> NormalizedJob:
    fields = WeWorkRemotelyNormalizer().normalize(raw)
    return NormalizedJob(
        id="1", source=raw.source, source_id=raw.source_id, source_type="rss", **fields
    )


async def _job(**item: str) -> NormalizedJob:
    [raw] = await _fetch({MAIN: httpx.Response(200, text=_feed(_item("acme-1", **item)))})
    return _normalize(raw)


async def test_merges_category_feeds_and_keeps_each_job_once() -> None:
    jobs = await _fetch(
        {
            MAIN: httpx.Response(200, text=_feed(_item("acme-1", campaign="all"))),
            BACKEND: httpx.Response(
                200, text=_feed(_item("acme-1", campaign="back-end"), _item("acme-2"))
            ),
        }
    )

    assert [job.source_id for job in jobs] == ["acme-1", "acme-2"]


@pytest.mark.parametrize(
    "broken", [httpx.Response(503), httpx.Response(200, text="<html><body>Hi</body></html>")]
)
async def test_one_broken_feed_does_not_lose_the_others(broken: httpx.Response) -> None:
    jobs = await _fetch(
        {
            MAIN: httpx.Response(200, text=_feed(_item("acme-1"))),
            BACKEND: broken,
            DEVOPS: httpx.Response(200, text=_feed(_item("acme-3"))),
        }
    )

    assert [job.source_id for job in jobs] == ["acme-1", "acme-3"]


async def test_raises_when_every_feed_fails() -> None:
    with pytest.raises(httpx.HTTPStatusError):
        await _fetch({MAIN: httpx.Response(503), BACKEND: httpx.Response(503)})


async def test_url_has_no_tracking_parameters() -> None:
    assert (await _job()).url == "https://weworkremotely.com/remote-jobs/acme-1"


async def test_keeps_employment_type_and_expiry() -> None:
    job = await _job()

    assert job.employment_type == "full_time"
    assert job.expiry_date == datetime(2027, 1, 29, 12, 5, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("country", "expected"),
    [
        ("", []),
        ("🇨🇦 Canada and 🇺🇸 United States of America", ["Canada", "United States"]),
        (
            "🇧🇴 Bolivia (Plurinational State of), 🇨🇿 Czechia, and 🇬🇧 United Kingdom of Great"
            " Britain and Northern Ireland",
            ["Bolivia", "Czech Republic", "United Kingdom"],
        ),
    ],
)
async def test_reads_allowed_countries(country: str, expected: list[str]) -> None:
    assert (await _job(country=country)).countries == expected


async def test_anywhere_job_limited_to_one_country_is_not_open_to_others() -> None:
    assert can_apply_from(await _job(country=""), "Ecuador")
    assert not can_apply_from(await _job(country="🇨🇦 Canada"), "Ecuador")


@pytest.mark.parametrize(
    ("skills", "expected"),
    [
        ("", []),
        ("Python", ["Python"]),
        ("Django and Python", ["Django", "Python"]),
        ("PHP, Laravel, and Vue.js", ["PHP", "Laravel", "Vue.js"]),
        (
            "Data Structures and Algorithms, Go, and  SQL",
            ["Data Structures and Algorithms", "Go", "SQL"],
        ),
    ],
)
async def test_splits_skill_sentence(skills: str, expected: list[str]) -> None:
    assert (await _job(skills=skills)).skills == [*expected, "Back-End Programming"]
