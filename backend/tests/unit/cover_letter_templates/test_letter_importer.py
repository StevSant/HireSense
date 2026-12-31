from __future__ import annotations

import pymupdf
import pytest

from hiresense.cover_letter_templates.domain import LetterImporter

TEX = r"""\documentclass{article}
\begin{document}
\begin{center}
  {\LARGE \textbf{Cover Letter}}\\[6pt]
  {\large Alex}
\end{center}
\vspace{20pt}
\noindent Dear Hiring Manager,

\vspace{10pt}

I enjoy solving problems --- not only large ones.

I care about quality \& scale at Acme~Corp,\\[6pt]
``always''.

\noindent Sincerely,\\
Alex
\end{document}
"""


def test_imports_a_tex_letter_as_plain_text() -> None:
    parts = LetterImporter().parse(TEX.encode(), ".tex")

    assert parts.opening == "Dear Hiring Manager,"
    assert parts.body == (
        "I enjoy solving problems — not only large ones.\n\nI care about quality & scale at "
        'Acme Corp, "always".'
    )
    assert parts.signature == "Sincerely,\nAlex"


def test_imports_a_pdf_letter_joining_wrapped_lines() -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Dear Hiring Team,")
    page.insert_text((50, 120), ["I enjoy solving inef-", "ficient, Domain-", "Driven problems."])
    page.insert_text((50, 200), "Sincerely,")

    parts = LetterImporter().parse(doc.tobytes(), ".pdf")

    assert parts.opening == "Dear Hiring Team,"
    assert parts.body == "I enjoy solving inefficient, Domain-Driven problems."


@pytest.mark.parametrize(
    ("content", "extension"),
    [
        (b"%PDF-1.7 broken", ".pdf"),
        (b"not a pdf", ".pdf"),
        (b"\xff\xfe\x00", ".tex"),
        (b"   ", ".tex"),
        (b"hello", ".docx"),
    ],
)
def test_rejects_files_without_readable_letter_text(content: bytes, extension: str) -> None:
    with pytest.raises(ValueError):
        LetterImporter().parse(content, extension)
