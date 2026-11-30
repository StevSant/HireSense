from __future__ import annotations

from hiresense.runner.dom_serializer import MAX_LABEL_CHARS
from hiresense.runner.normalize_field_type import normalize_field_type


def fingerprint_matches(
    *,
    expected_label: str,
    expected_type: str,
    live_label: str,
    live_type: str,
) -> bool:
    """True when a live element is still the field the serializer described.

    `expected_*` come from the observation the runner sent to the server;
    `live_*` are read from whatever element the selector resolves to right now.
    A valid, unique selector that resolves to the WRONG element is otherwise
    indistinguishable from a correct one -- Playwright's strict mode only
    rejects ambiguous selectors, not misdirected ones.

    Labels are compared with all whitespace removed and case folded: the
    serializer joins text nodes with spaces and the DOM does not, and neither
    difference means a different field. The serializer truncates labels, so a
    label at that cap only has to be a prefix of the live one.

    Known limit: when BOTH labels are empty, only the field type is compared,
    so a swap between two unlabelled inputs of the same type passes. There is
    nothing else stable to compare; the serializer's structural `_css_path`
    selectors are what make such a swap unlikely in practice.
    """
    if normalize_field_type(live_type) != expected_type:
        return False
    want = "".join(expected_label.split()).casefold()
    got = "".join(live_label.split()).casefold()
    if want == got:
        return True
    return len(expected_label) >= MAX_LABEL_CHARS and got.startswith(want)
