from collections import OrderedDict
from dataclasses import dataclass

from app.protocol.schemas import Message


@dataclass
class Conversation:
    messages: list[Message]
    worker_id: str
    url: str


class ConversationStore:
    """Bounded in-memory history; no browser URLs or message content in logs."""

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.data: OrderedDict[str, Conversation] = OrderedDict()

    def get(self, key: str | None) -> Conversation | None:
        if key is None or key not in self.data:
            return None
        self.data.move_to_end(key)
        return self.data[key]

    def put(self, key: str, value: Conversation) -> None:
        self.data[key] = value
        self.data.move_to_end(key)
        while len(self.data) > self.capacity:
            self.data.popitem(last=False)
