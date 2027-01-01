from __future__ import annotations

import re

from hiresense.applications.domain.field_fill import FieldFill

# Canonical Apply Assist field key -> lowercase label substrings a client matches
# against an ATS form's visible field labels. Grounded in real Greenhouse / Lever
# / Ashby application forms, whose label wording is largely ATS-agnostic, so one
# shared map serves all of them; per-ATS overrides can be layered on later.
_LABEL_PATTERNS: dict[str, list[str]] = {
    "first_name": ["first name"],
    "last_name": ["last name", "apellido"],
    "full_name": ["full name"],
    "preferred_name": ["preferred name", "preferred first name"],
    "email": ["email", "e-mail", "correo electr"],
    "phone": ["phone", "mobile", "telephone", "teléfono", "telefono"],
    "location": ["location", "city", "current location", "where are you"],
    "linkedin_url": ["linkedin"],
    "github_url": ["github"],
    "portfolio_url": ["portfolio", "website", "personal site"],
    "work_authorization": ["work authorization", "authorized to work", "right to work"],
    "requires_visa_sponsorship": ["sponsorship", "visa", "require sponsorship"],
    "desired_salary": ["salary", "expected salary", "compensation expectation"],
    "years_of_experience": ["years of experience", "years experience"],
    "willing_to_relocate": ["relocate", "relocation"],
    "start_availability": ["availability", "start date", "notice period", "when can you start"],
}


def _starts_a_word(pattern: str, text: str) -> bool:
    """So that "location" is not found inside "relocation"."""
    return re.search(rf"(?<!\w){re.escape(pattern)}", text) is not None


def match_canonical_key(label: str) -> str | None:
    """Map a form field's visible label onto a canonical profile key.

    The per-field counterpart to `build_autofill_plan`, for clients that walk a
    live form rather than build a plan up front. Returns the first canonical key
    whose label patterns start a word in `label`, or None when nothing matches.
    Exposed publicly so other modules never reach into `_LABEL_PATTERNS`.
    """
    haystack = (label or "").casefold()
    if not haystack:
        return None
    for key, patterns in _LABEL_PATTERNS.items():
        if any(_starts_a_word(pattern, haystack) for pattern in patterns):
            return key
    return None


def build_autofill_plan(ats_type: str | None, prefill: dict[str, object]) -> list[FieldFill]:
    """Turn a candidate's prefill values into per-field autofill instructions for
    an ATS form.

    Only ATS-form jobs are autofillable, so a falsy `ats_type` (a redirect or
    unknown job from Phase 0 classification) yields an empty plan. Output order
    is stable (label-map order) so clients and tests are deterministic.
    """
    if not ats_type:
        return []
    plan: list[FieldFill] = []
    for key, patterns in _LABEL_PATTERNS.items():
        if key in prefill:
            plan.append(
                FieldFill(
                    canonical_key=key,
                    value=prefill[key],
                    label_patterns=list(patterns),
                )
            )
    return plan
