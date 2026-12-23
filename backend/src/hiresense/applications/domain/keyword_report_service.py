from __future__ import annotations

import re
import uuid
from typing import Any

from hiresense.applications.domain.keyword_report import KeywordReport, PostingKeyword
from hiresense.applications.domain.keyword_vocabulary import KEYWORD_VOCABULARY
from hiresense.applications.ports import ApplicationRepositoryPort
from hiresense.shared.kernel import SKILL_ALIASES, normalize_skill
from hiresense.shared.kernel.exceptions import NotFoundError

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE_RE = re.compile(r"\+?\d(?:[\s().-]*\d){7,}")
_AMBIGUOUS_LENGTH = 2


def tex_to_text(tex: str) -> str:
    """Flatten LaTeX to searchable text, keeping every macro's *arguments*.

    Deliberately cruder than the profile parser's stripper, which drops unknown
    commands together with their content — here that would report a skill
    written as ``\\cvskill{Python}`` as missing.
    """
    _, marker, body = tex.partition("\\begin{document}")
    text = body if marker else tex
    text = re.sub(r"(?<!\\)%.*", "", text)
    text = text.replace("\\\\", "\n")
    text = re.sub(r"\\([&%$#_{}])", r"\1", text)
    text = re.sub(r"\\[a-zA-Z]+\*?", " ", text)
    return re.sub(r"[{}~]", " ", text)


def _pattern(term: str) -> re.Pattern[str]:
    # Lookarounds instead of \b: "c++", "c#" and ".net" start or end on
    # non-word characters, and "java" must not match inside "javascript".
    before, after = r"(?<![\w+#])", r"(?![\w+#])"
    if len(term) <= _AMBIGUOUS_LENGTH:
        # "go", "ts", "ml": only trust the capitalised spellings.
        forms = "|".join(re.escape(form) for form in {term.capitalize(), term.upper()})
        return re.compile(f"{before}(?:{forms}){after}")
    flexible = re.escape(term).replace(r"\ ", r"[\s-]+")
    return re.compile(f"{before}{flexible}{after}", re.IGNORECASE)


def count_mentions(keyword: str, text: str) -> int:
    """Occurrences of a canonical keyword under any of its known spellings."""
    spellings = {keyword, *(alias for alias, canon in SKILL_ALIASES.items() if canon == keyword)}
    # Longest first and consumed as matched, so "react.js" is not counted twice.
    total = 0
    for spelling in sorted(spellings, key=len, reverse=True):
        text, found = _pattern(spelling).subn(" ", text)
        total += found
    return total


class KeywordReportService:
    """Compares a posting's keywords with the CV that would be sent for it."""

    def __init__(
        self,
        *,
        repository: ApplicationRepositoryPort,
        tracking_service: Any,
        profile_service: Any,
    ) -> None:
        self._repo = repository
        self._tracking = tracking_service
        self._profiles = profile_service

    def build(self, application_id: uuid.UUID, *, language: str) -> KeywordReport:
        self._tracking.get(application_id)  # NotFoundError -> 404 when missing
        snapshot = self._repo.get_snapshot(application_id)
        description = snapshot.description if snapshot is not None else ""
        optimization = self._repo.get_latest_optimization(application_id)
        cv_language = optimization.cv_language if optimization is not None else language
        profile = self._profiles.get_for_language(cv_language)
        if optimization is None and profile is None:
            raise NotFoundError("Upload your CV first to check it against this posting")

        base_text = tex_to_text(profile.raw_tex) if profile is not None else ""
        cv_text = tex_to_text(optimization.optimized_tex) if optimization is not None else base_text
        known_skills = (
            {normalize_skill(s) for s in profile.skills} if profile is not None else set()
        )

        present: list[PostingKeyword] = []
        recoverable: list[PostingKeyword] = []
        missing: list[PostingKeyword] = []
        required = list(snapshot.required_skills or []) if snapshot is not None else []
        for keyword in self._keywords(required, description):
            entry = PostingKeyword(
                keyword=keyword, mentions=max(1, count_mentions(keyword, description))
            )
            if count_mentions(keyword, cv_text):
                present.append(entry)
            elif keyword in known_skills or count_mentions(keyword, base_text):
                recoverable.append(entry)
            else:
                missing.append(entry)
        for group in (present, recoverable, missing):
            group.sort(key=lambda k: (-k.mentions, k.keyword))

        total = len(present) + len(recoverable) + len(missing)
        return KeywordReport(
            tailored=optimization is not None,
            cv_language=cv_language,
            coverage=round(len(present) / total, 4) if total else None,
            present=present,
            recoverable=recoverable,
            missing=missing,
            warnings=self._warnings(cv_text),
        )

    @staticmethod
    def _keywords(required_skills: list[str], description: str) -> list[str]:
        if required_skills:
            candidates = [normalize_skill(skill) for skill in required_skills]
        else:
            candidates = [
                normalized
                for normalized in map(normalize_skill, KEYWORD_VOCABULARY)
                if count_mentions(normalized, description)
            ]
        return [keyword for keyword in dict.fromkeys(candidates) if keyword]

    @staticmethod
    def _warnings(cv_text: str) -> list[str]:
        warnings = []
        if not _EMAIL_RE.search(cv_text):
            warnings.append("No email address found in the CV text.")
        if not _PHONE_RE.search(cv_text):
            warnings.append("No phone number found in the CV text.")
        return warnings
