from __future__ import annotations

import csv
import io
import logging
from pathlib import Path

from hiresense.network.domain import normalize_company

logger = logging.getLogger(__name__)

_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


class CsvH1bEmployerIndex:
    """Employer lookup over a file exported from the USCIS H-1B Employer Data Hub.

    The export has shipped both as comma-separated UTF-8 and tab-separated
    UTF-16, and has renamed its approval column, so all of those are accepted.
    A missing or unreadable file leaves every employer unknown and says so in
    the log; it never makes an employer look like a non-sponsor.
    """

    def __init__(self, path: str) -> None:
        self._approvals: dict[str, int] = {}
        if not path:
            return
        try:
            self._approvals = _load(Path(path))
        except (OSError, ValueError, csv.Error) as exc:
            logger.warning("H-1B employer data could not be read from %s: %s", path, exc)

    def approvals_for(self, company: str) -> int | None:
        return self._approvals.get(normalize_company(company))


def _load(path: Path) -> dict[str, int]:
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw.startswith(_UTF16_BOMS) else "utf-8-sig")
    header = text.split("\n", 1)[0]
    rows = csv.reader(io.StringIO(text), delimiter="\t" if "\t" in header else ",")
    columns = [name.strip().lower() for name in next(rows, [])]
    employer = _find(columns, "employer")
    approvals = _find(columns, "new employment approval", "initial approval")
    totals: dict[str, int] = {}
    for row in rows:
        if len(row) <= max(employer, approvals):
            continue
        key = normalize_company(row[employer])
        count = row[approvals].strip().replace(",", "")
        if key and count.isdigit():
            totals[key] = totals.get(key, 0) + int(count)
    return totals


def _find(columns: list[str], *prefixes: str) -> int:
    for index, name in enumerate(columns):
        if name.startswith(prefixes):
            return index
    raise ValueError(f"no column named like {prefixes[0]!r}")
