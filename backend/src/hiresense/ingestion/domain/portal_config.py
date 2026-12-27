from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel


class PortalEntry(BaseModel):
    name: str
    platform: Literal[
        "greenhouse",
        "lever",
        "ashby",
        "workable",
        "smartrecruiters",
        "recruitee",
        "workday",
        "thoughtworks",
        "globant",
        "xml_feed",
        "auto",
        "scraper",
    ]
    board_id: str
    categories: list[str] = []
    careers_url: str | None = None
    # Limits a Workday board to postings matching this text; empty means all.
    search: str = ""
    render: Literal["http", "browser"] = "http"
    selectors: dict[str, str] = {}
    enabled: bool = True


class PortalsConfig(BaseModel):
    portals: list[PortalEntry]


def load_portals_config(path: Path) -> PortalsConfig:
    """Load and validate portals.yml from the given path."""
    if not path.exists():
        raise FileNotFoundError(f"Portals config not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return PortalsConfig.model_validate(data)
