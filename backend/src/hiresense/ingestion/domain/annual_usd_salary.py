from __future__ import annotations

import re

_OTHER_CURRENCY = re.compile(r"[€£₹]|\b(?!USD\b)[A-Z]{3}\b|\b[A-Z]{1,2}\$")
_NOT_ANNUAL = re.compile(
    r"(?:/|\bper\s+|\ban?\s+)\s*(?:h|hr|hour|d|day|w|wk|week|mo|month)\b", re.I
)
_AMOUNT = re.compile(r"(\d[\d,]{0,11}(?:\.\d+)?)\s*(k)?(?![\d%])", re.I)
_RETIREMENT_PLAN = re.compile(r"\b401\s*\(?k\)?", re.I)
# Below this a figure is an hourly rate, an equity share or a typo.
_MIN_ANNUAL = 10_000


def annual_usd_salary(text: str | None) -> int | None:
    """Top of a stated yearly US-dollar range; None when it is not clearly one."""
    if not text or not re.search(r"\$|\bUSD\b", text):
        return None
    text = _RETIREMENT_PLAN.sub("", text)
    if _OTHER_CURRENCY.search(text) or _NOT_ANNUAL.search(text):
        return None
    amounts = [
        float(number.replace(",", "")) * (1000 if thousands else 1)
        for number, thousands in _AMOUNT.findall(text)
    ]
    top = max(amounts, default=0)
    return int(top) if top >= _MIN_ANNUAL else None
