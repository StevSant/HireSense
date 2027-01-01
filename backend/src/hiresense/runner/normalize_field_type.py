from __future__ import annotations

# Input types the server understands as distinct value kinds. Anything else an
# employer page invents (`type="foo"`) is reported as plain text.
_VALUE_TYPES = ("text", "email", "tel", "url", "number", "date", "password", "search")
_STRUCTURAL_TYPES = (
    "textarea",
    "select",
    "combobox",
    "file",
    "checkbox",
    "radio",
    "submit",
    "button",
)


def normalize_field_type(raw_type: str) -> str:
    """Map a raw element type onto the vocabulary a PageObservation carries.

    Shared by the serializer, which emits it, and the pre-action target check,
    which compares the live element against it. One function is what keeps the
    two from disagreeing about what counts as the "same" field type.
    """
    field_type = (raw_type or "").casefold()
    if field_type in _VALUE_TYPES or field_type in _STRUCTURAL_TYPES:
        return field_type
    return "text"
