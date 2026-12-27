from __future__ import annotations

import re

from hiresense.shared.kernel.letter_parts import LetterParts

# Both patterns must match a whole short line, so a sentence that merely starts
# with "Dear" or "Best" stays in the body.
_GREETING = re.compile(
    r"^(dear|hello|hi|to whom|estimad\w+|hola|a quien)\b.{0,70}[,:]$", re.IGNORECASE
)
_SIGN_OFF = re.compile(
    r"^(sincerely( yours)?|yours (sincerely|truly|faithfully)|(best|kind|warm) regards|regards|best"
    r"|thank you|thanks|atentamente|cordialmente|saludos( cordiales)?|un saludo)[,.]?$",
    re.IGNORECASE,
)


def split_letter(text: str) -> LetterParts:
    """Split a plain-text letter, dropping any letterhead above the greeting."""
    lines = [line.strip() for line in text.strip().splitlines()]
    greeting = next((i for i, line in enumerate(lines) if _GREETING.match(line)), None)
    start = 0 if greeting is None else greeting + 1
    sign_off = next(
        (i for i in range(len(lines) - 1, start - 1, -1) if _SIGN_OFF.match(lines[i])),
        len(lines),
    )
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines[start:sign_off])).strip()
    return LetterParts(
        opening="" if greeting is None else lines[greeting],
        body=body,
        signature="\n".join(line for line in lines[sign_off:] if line),
    )
