from __future__ import annotations

from collections.abc import Iterable

from hiresense.shared.kernel.skill_surface_form import skill_surface_form


def build_skill_set(skills: Iterable[str]) -> set[str]:
    """Turn profile skills into the lookup set used by the skill-overlap scorers.

    CV-parsed skills often carry a level, e.g. "Python (primary)", which would
    never equal a job's plain "python" tag. Aliases are deliberately left
    unresolved: the scorers also search prose for these terms, and a canonical
    form like "go" would match ordinary English.
    """
    return {form for skill in skills if (form := skill_surface_form(skill))}
