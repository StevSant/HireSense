import pytest
from langchain_core.language_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from hiresense.shared.adapters.llm.langchain_adapter import LangChainLLMAdapter
from hiresense.shared.adapters.llm.message_text import message_text

THINKING_REPLY = [
    {"type": "thinking", "thinking": "The user wants JSON.", "signature": "abc"},
    {"type": "text", "text": '{"ok": '},
    {"type": "text", "text": "true}"},
]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("plain", "plain"),
        (THINKING_REPLY, '{"ok": true}'),
        (["a", "b"], "ab"),
        ([], ""),
        (None, ""),
    ],
)
def test_message_text(content: object, expected: str) -> None:
    assert message_text(content) == expected


@pytest.mark.asyncio
async def test_complete_returns_only_the_reply_from_a_model_that_thinks() -> None:
    model = GenericFakeChatModel(messages=iter([AIMessage(content=THINKING_REPLY)]))

    assert await LangChainLLMAdapter(model).complete("hi") == '{"ok": true}'
