from pathlib import Path

import pytest

from hiresense.ingestion.infrastructure import CsvH1bEmployerIndex

HEADER = "Fiscal Year,Employer (Petitioner) Name,New Employment Approval,Continuation Approval\n"


def _write(path: Path, text: str, encoding: str = "utf-8") -> str:
    path.write_text(text, encoding=encoding)
    return str(path)


def test_sums_new_approvals_across_name_variants(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "h1b.csv",
        HEADER + '2025,ACME INC,3,90\n2026,"Acme, Inc.","1,002",1\n2026,OTHER LLC,0,5\n',
    )
    index = CsvH1bEmployerIndex(path)

    assert index.approvals_for("Acme") == 1005
    assert index.approvals_for("Other") == 0
    assert index.approvals_for("Unknown Startup") is None


def test_reads_the_tab_separated_utf16_export(tmp_path: Path) -> None:
    text = HEADER.replace(",", "\t") + "2026\tACME INC\t7\t0\n"

    index = CsvH1bEmployerIndex(_write(tmp_path / "h1b.csv", text, encoding="utf-16"))

    assert index.approvals_for("Acme Inc.") == 7


def test_accepts_the_older_column_name(tmp_path: Path) -> None:
    path = _write(tmp_path / "h1b.csv", "Employer,Initial Approval\nACME,4\n")

    assert CsvH1bEmployerIndex(path).approvals_for("acme") == 4


def test_no_file_configured_means_unknown() -> None:
    assert CsvH1bEmployerIndex("").approvals_for("Acme") is None


@pytest.mark.parametrize("content", ["", "Name,City\nACME,Austin\n"])
def test_an_unusable_file_is_reported_and_leaves_everything_unknown(
    tmp_path: Path, content: str, caplog: pytest.LogCaptureFixture
) -> None:
    index = CsvH1bEmployerIndex(_write(tmp_path / "h1b.csv", content))

    assert index.approvals_for("Acme") is None
    assert "H-1B employer data" in caplog.text
