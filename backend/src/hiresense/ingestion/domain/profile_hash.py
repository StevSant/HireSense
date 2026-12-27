from __future__ import annotations

import hashlib


def score_profile_hash(skills: list[str], summary: str) -> str:
    """Stable content hash of the candidate profile, used to key match caches.

    Editing the CV (skills or section text) changes this hash, which
    transparently invalidates any cached quick/deep match scores for that
    profile — a later request recomputes against the new content. The whole
    text counts: the scorers read past any prefix, so hashing only the start
    kept stale scores after an edit further down the CV.
    """
    raw = f"{' '.join(skills)}\n{summary}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
