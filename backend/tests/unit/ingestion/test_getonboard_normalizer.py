from __future__ import annotations

from hiresense.ingestion.domain.job_scorer import score_job_against_skills
from hiresense.ingestion.domain.models import NormalizedJob, RawJobListing
from hiresense.ingestion.domain.normalizers import GetOnBoardNormalizer


def _raw(attributes: dict, source_id: str = "1") -> RawJobListing:
    return RawJobListing(
        source="getonboard",
        source_id=source_id,
        raw_data={
            "attributes": attributes,
            "links": {"public_url": "https://www.getonbrd.com/jobs/x"},
            "relationships": {"tags": {"data": []}},
        },
    )


def test_remote_local_captures_country_restriction() -> None:
    """getonbrd 'remote_local' = remote but restricted to listed countries
    ("Remote (Chile)"). The normalizer must keep the country so strict-location
    filtering can hide it for users elsewhere."""
    out = GetOnBoardNormalizer().normalize(
        _raw(
            {
                "title": "Desarrollador Multi Agente IA",
                "company_name": "jurispeed",
                "remote": True,
                "remote_modality": "remote_local",
                "countries": ["Chile"],
                "description": "desc",
            }
        )
    )
    assert out["remote_modality"] == "remote"
    assert out["countries"] == ["Chile"]
    assert out["location"] == "Chile (Remote)"


def test_worldwide_remote_has_no_country_restriction() -> None:
    out = GetOnBoardNormalizer().normalize(
        _raw(
            {
                "title": "Backend Engineer",
                "company_name": "acme",
                "remote": True,
                "remote_modality": "remote_local",
                "countries": [],
                "description": "desc",
            }
        )
    )
    assert out["remote_modality"] == "remote"
    assert out["countries"] == []
    assert out["location"] == "Remote"


def test_company_id_fallback_survives_unresolved_company_enrichment() -> None:
    out = GetOnBoardNormalizer().normalize(
        _raw(
            {
                "title": "Backend Engineer",
                "company": {"data": {"id": 123}},
                "remote": True,
                "remote_modality": "remote_local",
                "countries": [],
                "description": "desc",
            }
        )
    )

    assert out["company"] == "123"


def _live_shaped_attributes() -> dict:
    """The live API carries tags under ``attributes`` as bare numeric ids."""
    return {
        "title": "Backend Engineer",
        "company_name": "acme",
        "category_name": "Programming",
        "tags": {"data": [{"id": 18, "type": "tag"}, {"id": 64, "type": "tag"}]},
        "description": "We build services with Python and PostgreSQL.",
    }


def test_category_is_not_reported_as_a_skill() -> None:
    out = GetOnBoardNormalizer().normalize(_raw(_live_shaped_attributes()))

    assert out["skills"] == []
    assert out["categories"] == ["Programming"]


def test_job_is_scored_from_its_description_when_tags_are_opaque() -> None:
    out = GetOnBoardNormalizer().normalize(_raw(_live_shaped_attributes()))
    job = NormalizedJob(id="1", source="getonboard", source_type="api", **out)

    score = score_job_against_skills(job, {"python", "postgresql"})

    assert score == 0.5


def test_named_tags_are_kept_and_numeric_ids_dropped() -> None:
    raw = _raw({"title": "Dev", "company_name": "acme"})
    raw.raw_data["relationships"] = {"tags": {"data": [{"id": "python"}, {"id": "1694"}]}}

    assert GetOnBoardNormalizer().normalize(raw)["skills"] == ["python"]
