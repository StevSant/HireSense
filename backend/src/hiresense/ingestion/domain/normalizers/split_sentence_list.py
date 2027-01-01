from __future__ import annotations


def split_sentence_list(text: str) -> list[str]:
    """Split a list written as prose: "A", "A and B" or "A, B, and C"."""
    if "," not in text:
        parts = text.split(" and ", 1)
    else:
        *first, last = text.split(",")
        parts = [*first, last.strip().removeprefix("and ")]
    return [part.strip() for part in parts if part.strip()]
