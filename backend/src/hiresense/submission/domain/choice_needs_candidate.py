from __future__ import annotations

import re
import unicodedata

# Word beginnings of questions only the candidate may answer: agreements and
# declarations, which bind them, and demographic questions, which are voluntary.
_CANDIDATE_ONLY = re.compile(
    r"\b(agree|arbitrat|acknowledg|consent|certif|attest|declar|confirm|policy|policies|"
    r"privacy|terms|gender|sex\b|sexual|race\b|racial|ethnic|hispanic|latin[oax]\b|veteran|"
    r"disab|transgender|pronoun|religio|marital|"
    r"accept|understood|i understand|(have|please) read|non.?compete|background check|"
    r"identify|describe yourself|lgbt|orientation|age\b|(date of |year of )?birth|"
    r"(fe)?male\b|(wo)?man\b|non.?binary|asian|black\b|white\b|caucasian|"
    r"acept|acuerdo|consent|politica|privacidad|genero|raza|etni|discapac|nacimiento|edad\b)"
)


def choice_needs_candidate(label: str, options: list[str]) -> bool:
    """True when a question is an agreement or a demographic one.

    The options are read too: a neutral label can hide "I agree to the terms".
    """
    text = unicodedata.normalize("NFKD", " ".join([label, *options]).casefold())
    plain = "".join(char for char in text if not unicodedata.combining(char))
    return _CANDIDATE_ONLY.search(plain) is not None
