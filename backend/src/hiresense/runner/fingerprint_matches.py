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
    so a swap between two unlabelled inputs of the same type passes. Comparing
    `name`/`id` as well would add nothing (#270): `name` is already the last
    label fallback on both sides, so an empty label means the field has no
    `name`, or carries an empty `<label>` and was selected by its `id`/`name`;
    and whenever a field has an `id` or `name`, the serializer's selector is
    built from it (`#id`, `tag[name=...]`), so the live match carries the same
    value by construction. Only a field with neither gets a positional
    `_css_path` selector, and the structural path is what makes a swap there
    unlikely in practice. The one thing an id comparison could still catch is
    such a field gaining an `id` after serialization -- which is also what a
    framework assigning generated ids on hydration looks like, so it would
    escalate healthy pages rather than catch swaps.
    """
    if normalize_field_type(live_type) != expected_type:
        return False
    want = "".join(expected_label.split()).casefold()
    got = "".join(live_label.split()).casefold()
    if want == got:
        return True
    return len(expected_label) >= MAX_LABEL_CHARS and got.startswith(want)
