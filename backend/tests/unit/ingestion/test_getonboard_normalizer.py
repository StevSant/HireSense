from __future__ import annotations

from hiresense.ingestion.domain.can_apply_from import can_apply_from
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


def _place(place_id: str, name: str) -> dict:
    return {"id": place_id, "attributes": {"name": name}}


def _live_remote_local(tenants: list[dict], regions: list[dict]) -> NormalizedJob:
    """The live API says only "Remote" in ``countries`` for restricted jobs."""
    out = GetOnBoardNormalizer().normalize(
        _raw(
            {
                "title": "AI Engineer",
                "company_name": "acme",
                "remote": True,
                "remote_modality": "remote_local",
                "countries": ["Remote"],
                "location_tenants": {"data": tenants},
                "location_regions": {"data": regions},
            }
        )
    )
    return NormalizedJob(id="1", source="getonboard", source_type="api", **out)


def test_remote_local_reads_the_allowed_countries_from_the_tenants() -> None:
    job = _live_remote_local([_place("chile", "Chile"), _place("peru", "Perú")], [])

    assert job.remote_modality == "remote"
    assert job.countries == ["Chile", "Peru"]
    assert job.location == "Chile, Peru (Remote)"
    assert can_apply_from(job, "Peru")
    assert not can_apply_from(job, "Ecuador")


def test_remote_local_region_covers_its_countries_but_shows_its_name() -> None:
    job = _live_remote_local([_place("mexico", "Mexico")], [_place("south_america", "Sudamérica")])

    assert job.location == "Mexico, South America (Remote)"
    assert can_apply_from(job, "Ecuador")
    assert can_apply_from(job, "Mexico")
    assert not can_apply_from(job, "Spain")


def test_remote_local_unknown_region_still_restricts_the_job() -> None:
    job = _live_remote_local([], [_place("europe", "Europe")])

    assert job.location == "Europe (Remote)"
    assert not can_apply_from(job, "Ecuador")


def test_remote_local_with_unnamed_places_stays_plain_remote() -> None:
    job = _live_remote_local([{"id": 24, "type": "tenant"}], [])

    assert job.location == "Remote"
    assert job.countries == []


def test_fully_remote_is_open_to_any_country() -> None:
    out = GetOnBoardNormalizer().normalize(
        _raw(
            {
                "title": "Dev",
                "company_name": "acme",
                "remote": True,
                "remote_modality": "fully_remote",
                "countries": ["Remote"],
            }
        )
    )

    assert out["location"] == "Remote"
    assert out["countries"] == []


def test_remote_local_country_names_are_english_whatever_the_api_says() -> None:
    job = _live_remote_local(
        [
            _place("brasil", "Brasil"),
            _place("dominican_republic", "República Dominicana"),
            _place("panama", "Panamá"),
        ],
        [],
    )

    assert job.countries == ["Brazil", "Dominican Republic", "Panama"]
