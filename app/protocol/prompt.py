"""One authoritative serializer for submission and context preflight."""

from app.protocol.harness import instructions
from app.protocol.message_adapter import serialize_messages
from app.protocol.schemas import ChatRequest


def serialized_prompt(body: ChatRequest) -> str:
    result = serialize_messages(body.messages)
    if body.model == "deepseek-ui-harness":
        result += instructions(body)
    return result
