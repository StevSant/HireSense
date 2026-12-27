from __future__ import annotations

from typing import Any


def message_text(content: Any) -> str:
    """Plain text of a LangChain message, which is a string or a list of blocks.

    Non-text blocks, such as a model's thinking, are dropped.
    """
    if isinstance(content, str):
        return content
    return "".join(
        block if isinstance(block, str) else block.get("text", "")
        for block in content or []
        if isinstance(block, str) or block.get("type") == "text"
    )
