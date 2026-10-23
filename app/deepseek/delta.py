from app.errors import GatewayError


class DeltaAccumulator:
    """Accept append-only snapshots and transient shortened rerenders.

    Already streamed bytes cannot be retracted by OpenAI SSE. A conflicting rewrite
    fails explicitly; silently merging it would corrupt the client's answer.
    """

    def __init__(self) -> None:
        self.text = ""

    def update(self, current: str, *, final: bool = False) -> str:
        if current.startswith(self.text):
            delta = current[len(self.text) :]
            self.text = current
            return delta
        if self.text.startswith(current) and not final:
            return ""
        raise GatewayError(
            "response_rewritten",
            "The UI rewrote already-streamed text; the response is incomplete.",
            502,
        )
