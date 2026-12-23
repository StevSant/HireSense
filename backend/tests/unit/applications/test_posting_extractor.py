from __future__ import annotations

import json
from datetime import datetime, timezone

from hiresense.applications.domain.posting_extractor import extract_posting

URL = "https://www.jobs.example.com/roles/1"


def _page(*blocks: object, body: str = "") -> str:
    scripts = "".join(
        f'<script type="application/ld+json">{b if isinstance(b, str) else json.dumps(b)}</script>'
        for b in blocks
    )
    return f"<html><head><title>Fallback title</title>{scripts}</head><body>{body}</body></html>"


POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Senior Backend Engineer",
    "description": "&lt;p&gt;Build APIs.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;",
    "hiringOrganization": {"@type": "Organization", "name": "Ben &amp; Co"},
    "datePosted": "2026-12-01",
    "jobLocationType": "TELECOMMUTE",
    "jobLocation": [
        {
            "address": {
                "addressLocality": "Quito",
                "addressRegion": "Pichincha",
                "addressCountry": {"@type": "Country", "name": "Ecuador"},
            }
        },
        {"address": {"addressCountry": "US"}},
    ],
    "baseSalary": {
        "currency": "USD",
        "value": {"minValue": 90000, "maxValue": "120000", "unitText": "YEAR"},
    },
}


def test_reads_structured_posting():
    draft = extract_posting(_page({"@type": "BreadcrumbList"}, POSTING), URL)
    assert draft.title == "Senior Backend Engineer"
    assert draft.company == "Ben & Co"
    assert draft.description == "Build APIs.\nPython"
    assert draft.location == "Quito, Pichincha, Ecuador; US"
    assert draft.remote_modality == "remote"
    assert draft.salary_range == "USD 90,000–120,000 / year"
    assert draft.posted_date == datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert draft.source == "jobs.example.com"


def test_finds_posting_inside_graph_and_list_types():
    nested = {"@graph": [{"@type": "WebPage"}, {**POSTING, "@type": ["JobPosting", "Thing"]}]}
    assert extract_posting(_page(nested), URL).title == "Senior Backend Engineer"


def test_skips_broken_blocks_and_tolerates_raw_newlines():
    raw = '{"@type": "JobPosting", "title": "Dev", "description": "line one\nline two"}'
    draft = extract_posting(_page("{not json", raw), URL)
    assert (draft.title, draft.description) == ("Dev", "line one\nline two")


def test_malformed_values_become_blanks_not_errors():
    odd = {
        "@type": "JobPosting",
        "title": None,
        "hiringOrganization": [],
        "jobLocation": "Remote",
        "baseSalary": {"value": {"minValue": "n/a", "maxValue": float("nan")}},
        "datePosted": "yesterday",
    }
    draft = extract_posting(_page(odd), URL)
    assert (draft.title, draft.company, draft.location) == ("", "", "Remote")
    assert (draft.salary_range, draft.posted_date) == (None, None)


def test_falls_back_to_page_text_without_chrome_or_guessed_company():
    body = "<nav>Menu</nav><main><h1>Data Analyst</h1><p>Do analysis.</p></main><footer>x</footer>"
    draft = extract_posting(_page(body=body), URL)
    assert draft.title == "Data Analyst"
    assert draft.company == ""
    assert "Do analysis." in draft.description
    assert "Menu" not in draft.description
