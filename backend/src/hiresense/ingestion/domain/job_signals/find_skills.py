from __future__ import annotations

import re

from hiresense.ingestion.domain.job_signals.skill_vocabulary import SKILL_VOCABULARY
from hiresense.shared.kernel import normalize_skill

# Spellings common in postings that are not candidate-skill aliases.
_SPELLINGS: dict[str, str] = {
    "amazon web services": "aws",
    "vue": "vue.js",
    "nextjs": "next.js",
    "rails": "ruby on rails",
    "rest apis": "rest api",
    "restful": "rest api",
    "llms": "llm",
    "large language models": "llm",
    "mcp": "model context protocol",
    "genai": "generative ai",
    "pyspark": "spark",
    "drf": "django rest framework",
}
_ALIASES = (
    *("postgres", "psql", "golang", "k8s", "gcp", "nodejs"),
    *("react.js", "reactjs", "react js", "js", "ml"),
)
_CANONICAL = {
    **{term: term for term in SKILL_VOCABULARY},
    **_SPELLINGS,
    **{alias: normalize_skill(alias) for alias in _ALIASES},
}
_PHRASES = tuple(
    (term, re.compile(rf"(?<![\w.+#/-]){re.escape(term)}(?![\w+#-])"))
    for term in _CANONICAL
    if " " in term
)
_TOKEN = re.compile(r"[\w.+#/-]+")
_JOINED = re.compile(r"[/-]")
# Ordinary English words unless capitalized and used like a technology.
_LISTED = (
    r"(?=\s*[,/);&]|\.?\s*$|\s+(?:and|or|developers?|engineers?|programming|services|backend)\b)"
)
_CASED: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Go", re.compile(r"(?<![\w-])Go" + _LISTED, re.M)),
    ("Rust", re.compile(r"(?<![\w-])Rust\b(?!-)")),
    ("Swift", re.compile(r"(?<![\w-])Swift\b(?!-)")),
    ("R", re.compile(r"(?<![\w&-])R(?!\s*&)" + _LISTED, re.M)),
)


CASED_SKILLS = frozenset(word.lower() for word, _ in _CASED)


def find_skills(text: str) -> frozenset[str]:
    """Technologies named in ``text``, in canonical spelling.

    Looks words up in a table instead of running one large alternation, which was
    several times slower over a corpus of thousands of postings.
    """
    if not text:
        return frozenset()
    lowered = text.lower()
    candidates = {word.rstrip(".-/") for word in set(_TOKEN.findall(lowered))}
    for word in tuple(candidates):
        # "Python/Django" and "AWS-native" name technologies too.
        if "/" in word or "-" in word:
            candidates.update(_JOINED.split(word))
    candidates.update(
        term for term, pattern in _PHRASES if term in lowered and pattern.search(lowered)
    )
    found = {_CANONICAL[word] for word in candidates & _CANONICAL.keys()}
    found.update(word.lower() for word, pattern in _CASED if word in text and pattern.search(text))
    return frozenset(found)
