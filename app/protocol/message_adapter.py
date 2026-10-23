import json

from app.protocol.schemas import Message


def serialize_messages(messages: list[Message]) -> str:
    """Deterministic UI transcript; labels are not real API role boundaries."""
    labels = {
        "system": "System Instructions",
        "developer": "System Instructions",
        "user": "User",
        "assistant": "Assistant",
        "tool": "Tool Result",
    }
    parts = []
    for message in messages:
        label = labels[message.role]
        if message.role == "tool":
            label += f" {message.tool_call_id}"
        content = message.content or ""
        # Harness replays reasoning_content to DeepSeek-compatible providers. Accept
        # that wire field, but replay only answers/tools into the stateless UI prompt.
        if message.tool_calls:
            content += "\n[Requested tool calls]\n" + json.dumps(
                [call.model_dump() for call in message.tool_calls], ensure_ascii=False
            )
        parts.append(f"[{label}]\n{content}")
    return "\n\n".join(parts)
