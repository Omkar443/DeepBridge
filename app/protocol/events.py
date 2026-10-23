from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReasoningDelta:
    """Text exposed by the website's public thinking panel, separate from the answer."""

    text: str


@dataclass(frozen=True, slots=True)
class RetryNotice:
    """Transport metadata; never presented as model-generated thinking."""

    attempt: int
    reason: str = "invalid_tool_response"
