from pydantic_settings import BaseSettings


class PortalsSettings(BaseSettings):
    """ATS portal scanning config + per-ATS public API URLs."""

    # Portal scanning
    portals_config_path: str = "ingestion/config/portals.yml"
    portal_scan_timeout: float = 30.0
    # Job pages fetched at once from a portal that needs one request per job.
    portal_detail_concurrency: int = 5
    # Seconds between requests to the same host for those portals.
    portal_request_interval: float = 0.5
    # Workday answers HTTP 429 above roughly eight requests a minute.
    workday_request_interval: float = 8.0
    # First pause (seconds) after a Workday 429, doubled each retry. The block
    # lasts about 15 seconds, longer than the general http_retry_base_delay.
    workday_retry_base_delay: float = 20.0
    greenhouse_api_url: str = "https://boards-api.greenhouse.io/v1/boards"
    lever_api_url: str = "https://api.lever.co/v0/postings"
    ashby_api_url: str = "https://api.ashbyhq.com/posting-api/job-board"
    # Workable public widget API: {base}/{board_id} where board_id is the
    # account subdomain. Returns the account's complete published job set.
    workable_api_url: str = "https://apply.workable.com/api/v1/widget/accounts"
    # SmartRecruiters public Posting API: {base}/{board_id}/postings where
    # board_id is the company identifier.
    smartrecruiters_api_url: str = "https://api.smartrecruiters.com/v1/companies"
    # Recruitee public Offers API. {company} is templated with the company
    # subdomain (the portal board_id) at fetch time.
    recruitee_api_url: str = "https://{company}.recruitee.com/api"
    # Thoughtworks public careers feed. One call returns the complete open set.
    thoughtworks_api_url: str = "https://www.thoughtworks.com/rest/careers/jobs"
    # Globant careers sitemap. Lists every open job page.
    globant_sitemap_url: str = "https://career-legacy.globant.com/sitemap.xml"
    # NOTE: Workday has no global base URL — every tenant lives on its own host,
    # so WorkdayAdapter derives /wday/cxs/{tenant}/{site}/jobs from each portal's
    # careers_url/board_id. Do not add a workday_api_url here.
