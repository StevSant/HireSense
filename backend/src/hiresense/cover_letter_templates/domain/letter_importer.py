from __future__ import annotations

import re

import pymupdf

from hiresense.profile.domain import LaTeXParser
from hiresense.profile.domain.latex_parser import ParsedSection
from hiresense.shared.kernel import LetterParts, split_letter


class LetterImporter:
    """Reads an existing cover letter file into editable template parts."""

    def parse(self, content: bytes, extension: str) -> LetterParts:
        """Raise ValueError when the file holds no readable letter text."""
        readers = {".tex": self._read_tex, ".pdf": self._read_pdf}
        reader = readers.get(extension)
        if reader is None:
            raise ValueError(f"Unsupported file type: {extension}. Allowed: .pdf, .tex")
        parts = split_letter(reader(content))
        # Source line wraps are not paragraph breaks.
        body = re.sub(r"(?<!\n)\n(?!\n)", " ", parts.body)
        if not body:
            raise ValueError("No letter text found in this file")
        return parts.model_copy(update={"body": body})

    @staticmethod
    def _read_tex(content: bytes) -> str:
        try:
            tex = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("The .tex file is not valid UTF-8 text") from exc
        document = tex.split(r"\begin{document}", 1)[-1]
        # Spacing arguments, non-breaking spaces and TeX quotes mean nothing as text.
        document = re.sub(r"\\\\(\[[^\]\n]*\])?[ \t]*\n?", r"\\\\", document)
        document = re.sub(r"(?<!\\)~", " ", document).replace("``", '"').replace("''", '"')
        sections = LaTeXParser().strip_section_content([ParsedSection(name="", content=document)])
        text = sections[0].content if sections else ""
        return text.replace("---", "—").replace("--", "–")

    @staticmethod
    def _read_pdf(content: bytes) -> str:
        try:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                blocks = [block[4].strip() for page in doc for block in page.get_text("blocks")]
        except (RuntimeError, ValueError) as exc:
            raise ValueError("The PDF could not be read") from exc
        text = "\n\n".join(block for block in blocks if block)
        # Rejoin words the typesetter hyphenated across lines.
        text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
        # "Domain-\nDriven" is a real compound: keep its hyphen.
        return re.sub(r"(?<=\w)-\n(?=[A-Z])", "-", text)
