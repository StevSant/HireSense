import pytest

from hiresense.admin.domain import neutralize_csv_formula


@pytest.mark.parametrize(
    "value",
    ["=SUM(A1)", "+1", "-1+cmd", "@SUM(A1)", "\tleading tab", "\rleading cr"],
)
def test_prefixes_cells_that_start_with_a_formula_trigger(value):
    assert neutralize_csv_formula(value) == f"'{value}"


@pytest.mark.parametrize("value", ["", "gpt-4o", "anthropic", "rate limit: =1", "a-b"])
def test_leaves_safe_cells_unchanged(value):
    assert neutralize_csv_formula(value) == value
