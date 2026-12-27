from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from hiresense.ingestion.adapters import JobXmlFeedAdapter
from hiresense.ingestion.domain.normalizers import JobXmlFeedNormalizer
from hiresense.ingestion.domain.portal_config import PortalEntry

FEED = """<?xml version="1.0" encoding="utf-8"?>
<source><publisher>Acme</publisher>
  <job>
    <title><![CDATA[Backend Engineer – P&C]]></title>
    <date><![CDATA[Sat, 26 Dec 2026 20:35:16 GMT]]></date>
    <referencenumber><![CDATA[00069]]></referencenumber>
    <url><![CDATA[https://jobs.test/00069/]]></url>
    <city><![CDATA[Lima]]></city><state><![CDATA[]]></state><country><![CDATA[Peru]]></country>
    <description><![CDATA[<p>Build <b>APIs</b></p>]]></description>
  </job>
  <job><title><![CDATA[No reference]]></title></job>
</source>"""
PORTAL = PortalEntry(
    name="Acme", platform="xml_feed", board_id="acme", careers_url="https://jobs.test/xml"
)


def _adapter(body: str) -> JobXmlFeedAdapter:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    return JobXmlFeedAdapter(http_client=httpx.AsyncClient(transport=transport), timeout=5.0)


@pytest.mark.asyncio
async def test_reads_every_identifiable_job_in_the_feed() -> None:
    (raw,) = await _adapter(FEED).fetch_portal(PORTAL)

    job = JobXmlFeedNormalizer().normalize(raw)

    assert raw.source_id == "00069"
    assert job["title"] == "Backend Engineer – P&C"
    assert job["company"] == "Acme"
    assert job["location"] == "Lima, Peru"
    assert job["countries"] == ["Peru"]
    assert job["url"] == "https://jobs.test/00069/"
    assert "Build APIs" in job["description"]
    assert job["posted_date"] == datetime(2026, 12, 26, 20, 35, 16, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_a_page_that_is_not_the_feed_is_an_error_not_an_empty_board() -> None:
    """An empty result would close every open job of the company."""
    with pytest.raises(ValueError, match="not a job feed"):
        await _adapter("<html><body>Blocked</body></html>").fetch_portal(PORTAL)


@pytest.mark.asyncio
async def test_requires_a_feed_url() -> None:
    with pytest.raises(ValueError, match="careers_url"):
        await _adapter(FEED).fetch_portal(PORTAL.model_copy(update={"careers_url": None}))


def test_unreadable_date_is_left_out() -> None:
    from hiresense.ingestion.domain.models import RawJobListing

    raw = RawJobListing(source="xml_feed", source_id="1", raw_data={"title": "x", "date": "soon"})

    assert JobXmlFeedNormalizer().normalize(raw)["posted_date"] is None


def test_refuses_a_feed_that_declares_entities() -> None:
    feed = b'<!DOCTYPE source [<!ENTITY a "aaaa">]><source><job><title>&a;</title></job></source>'

    with pytest.raises(ValueError, match="not a job feed"):
        JobXmlFeedAdapter._parse(feed, "Acme")
