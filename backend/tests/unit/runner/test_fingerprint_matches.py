from hiresense.runner import fingerprint_matches
from hiresense.runner.dom_serializer import MAX_LABEL_CHARS


def _match(expected_label, expected_type, live_label, live_type):
    return fingerprint_matches(
        expected_label=expected_label,
        expected_type=expected_type,
        live_label=live_label,
        live_type=live_type,
    )


def test_identical_fingerprints_match():
    assert _match("Email *", "email", "Email *", "email")


def test_whitespace_from_text_node_joins_is_ignored():
    """BeautifulSoup emits 'First name *' where the DOM gives 'First name*'."""
    assert _match("First name *", "text", "First name*", "text")


def test_case_is_ignored():
    assert _match("Email", "email", "EMAIL", "EMAIL")


def test_unknown_live_type_normalises_like_the_serializer():
    assert _match("Website", "text", "Website", "x-custom")


def test_different_label_does_not_match():
    assert not _match("Email", "email", "Phone", "email")


def test_different_type_does_not_match():
    assert not _match("Email", "email", "Email", "password")


def test_shorter_label_is_not_accepted_as_a_prefix():
    """'Name' must not match 'Name of referee' -- different field."""
    assert not _match("Name", "text", "Name of referee", "text")


def test_truncated_label_matches_as_a_prefix():
    full = "Why do you want this job? " * 30
    observed = full[:MAX_LABEL_CHARS]
    assert _match(observed, "textarea", full, "textarea")


def test_truncated_label_still_rejects_a_different_field():
    observed = "A" * MAX_LABEL_CHARS
    assert not _match(observed, "textarea", "B" * (MAX_LABEL_CHARS + 20), "textarea")
