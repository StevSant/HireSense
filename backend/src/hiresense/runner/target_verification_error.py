from __future__ import annotations


class TargetVerificationError(RuntimeError):
    """Raised when a selector cannot be shown to still point at its field.

    The runner escalates on it instead of typing or clicking. A selector that
    resolves to nothing, to several elements, or to an element whose label or
    type differs from what was observed is exactly the case where proceeding
    would put the candidate's data into the wrong field -- or press the wrong
    button, which cannot be undone.
    """

    def __init__(self, selector: str, reason: str) -> None:
        super().__init__(reason)
        self.selector = selector
        self.reason = reason
