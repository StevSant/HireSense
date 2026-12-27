from __future__ import annotations

import pytest

from hiresense.shared.kernel import split_letter


def test_splits_greeting_body_and_signature() -> None:
    parts = split_letter(
        "Cover Letter\nAlex\n\nDear Hiring Manager,\n\nI enjoy solving problems.\n\n"
        "My goal is reliability.\n\nSincerely,\nAlex"
    )

    assert parts.opening == "Dear Hiring Manager,"
    assert parts.body == "I enjoy solving problems.\n\nMy goal is reliability."
    assert parts.signature == "Sincerely,\nAlex"


def test_splits_a_spanish_letter() -> None:
    parts = split_letter("Estimado equipo:\n\nMe gusta resolver problemas.\n\nAtentamente,\nAlex")

    assert (parts.opening, parts.body) == ("Estimado equipo:", "Me gusta resolver problemas.")
    assert parts.signature == "Atentamente,\nAlex"


def test_keeps_the_whole_text_when_there_is_no_greeting_or_signature() -> None:
    parts = split_letter("First paragraph.\n\nSecond paragraph.")

    assert parts.opening == ""
    assert parts.body == "First paragraph.\n\nSecond paragraph."
    assert parts.signature == ""


@pytest.mark.parametrize(
    "sentence",
    [
        "Best practices matter to me, so I test everything I ship to production.",
        "Dear to me is the craft of building software that lasts for many years to come.",
        "Regards for quality run through all my work and the teams I have joined.",
    ],
)
def test_does_not_mistake_a_sentence_for_a_greeting_or_signature(sentence: str) -> None:
    text = f"Opening paragraph.\n\n{sentence}\n\nClosing paragraph."

    assert split_letter(text).body == text
