from __future__ import annotations

from hiresense.profile.domain.apply_profile import ApplyProfile


def render_career_facts(profile: ApplyProfile | None) -> str:
    """The declared facts job scoring needs, one per line; empty when none are set.

    A CV shows past titles, not the level being applied for: one finished
    internship made every scorer treat the candidate as an intern. Only
    career-stage facts are included. Salary and visa answers stay out of the
    prompt because they do not measure fit.
    """
    if profile is None:
        return ""
    lines: list[str] = []
    if profile.career_level is not None:
        lines.append(f"Career level: {profile.career_level.value}")
    if profile.years_of_experience is not None:
        lines.append(f"Years of paid experience: {profile.years_of_experience}")
    if profile.expected_graduation:
        lines.append(f"Expected graduation: {profile.expected_graduation}")
    return "\n".join(lines)
