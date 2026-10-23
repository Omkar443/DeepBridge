import asyncio
from contextlib import asynccontextmanager


class ConversationLocks:
    def __init__(self) -> None:
        self.entries: dict[str, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, key: str | None):
        if key is None:
            yield
            return
        lock, refs = self.entries.get(key, (asyncio.Lock(), 0))
        self.entries[key] = (lock, refs + 1)
        try:
            async with lock:
                yield
        finally:
            _, refs = self.entries[key]
            if refs == 1:
                del self.entries[key]
            else:
                self.entries[key] = (lock, refs - 1)
