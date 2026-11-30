from __future__ import annotations

# Leading characters that make Excel, LibreOffice or Google Sheets evaluate a
# cell as a formula (OWASP "CSV injection"). Tab and carriage return are
# included because some spreadsheet importers strip them and then evaluate
# whatever follows.
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def neutralize_csv_formula(value: str) -> str:
    """Return ``value`` made safe to open as a spreadsheet cell.

    A text cell starting with a formula trigger is prefixed with a single
    quote, which spreadsheets render as literal text. Apply this only to
    free-text columns: numeric columns must stay numeric, so a negative
    number is never passed through here.
    """
    if value.startswith(_FORMULA_TRIGGERS):
        return f"'{value}"
    return value
