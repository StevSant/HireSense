from __future__ import annotations

from hiresense.shared.kernel.skill_aliases import SKILL_ALIASES
from hiresense.shared.kernel.skill_surface_form import skill_surface_form


def normalize_skill(raw: str) -> str:
    """Reduce a skill string to a canonical comparable form.

    Lowercases, drops parenthetical qualifiers (e.g. "Python (primary)" ->
    "python"), trims edge punctuation/whitespace, collapses internal runs of
    whitespace, then resolves known aliases to their canonical spelling.
    Shared by every module that compares or aggregates skills so all bounded
    contexts agree on canonical forms.
    """
    text = skill_surface_form(raw)
    return SKILL_ALIASES.get(text, text)
