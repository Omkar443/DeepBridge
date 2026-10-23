class GatewayError(Exception):
    def __init__(self, kind: str, message: str, status: int = 503) -> None:
        super().__init__(message)
        self.kind, self.message, self.status = kind, message, status

    def payload(self) -> dict:
        error_type = (
            "invalid_request_error" if self.kind == "context_length_exceeded" else self.kind
        )
        return {"error": {"type": error_type, "message": self.message, "code": self.kind}}


def prompt_too_long(actual_chars: int, maximum_chars: int) -> GatewayError:
    return GatewayError(
        "context_length_exceeded",
        f"Prompt is too long for SeekBridge: {actual_chars} serialized characters exceed "
        f"the configured limit of {maximum_chars} characters (MAX_PROMPT_CHARS). "
        "The request includes chat history and tool instructions. Compact the conversation "
        "or start a new session in the same workspace with a concise project summary. "
        "No prompt was submitted to the browser.",
        400,
    )


def context_bytes_exceeded(actual: int, maximum: int) -> GatewayError:
    return GatewayError(
        "context_length_exceeded",
        f"Serialized context has {actual} UTF-8 bytes, exceeding CONTEXT_BUDGET_BYTES={maximum}. "
        "This is a conservative local capacity guard, not an exact native token count. "
        "Original evidence is preserved; no browser request was sent.",
        400,
    )


# These failures need normal user/service resolution, never replacement navigation.
CONTROL_BLOCKS = frozenset(
    {
        "upstream_access_denied",
        "upstream_unavailable",
        "service_challenge",
        "authentication_required",
        "rate_limited",
        "concurrency_limited",
    }
)


def control_error(kind: str) -> GatewayError:
    if kind == "authentication_required":
        return authentication_required()
    messages = {
        "chat_exhausted": (
            "DeepSeek reported that this conversation has reached its length limit."
        ),
        "upstream_access_denied": (
            "DeepSeek's website returned HTTP 403. Browser recovery is paused. "
            "Check the visible browser and complete normal access/login there; "
            "the gateway cannot change CloudFront access policy."
        ),
        "upstream_unavailable": "DeepSeek's website is unavailable. No prompt was retried.",
        "service_challenge": (
            "DeepSeek requires normal manual verification in the visible browser. "
            "Recovery is paused."
        ),
        "rate_limited": (
            "DeepSeek rate limited this account. Wait before another request; recovery is paused."
        ),
        "concurrency_limited": (
            "DeepSeek restricted simultaneous responses. Reduce concurrency; recovery is paused."
        ),
    }
    return GatewayError(
        kind,
        messages.get(kind, "DeepSeek's chat input is unavailable."),
        429 if kind.endswith("limited") else 503,
    )


def authentication_required() -> GatewayError:
    return GatewayError(
        "authentication_required",
        "DeepSeek login is required. Run python -m app.cli login again.",
        401,
    )
