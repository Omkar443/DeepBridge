"""One cooperative submission/cooldown clock per browser account, never a bypass."""

import asyncio
import math
from time import perf_counter

from app.config import Settings
from app.errors import GatewayError


class SubmissionThrottle:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.not_before = self.last_slot = 0.0
        self.rejections = 0
        self.burst_count = 0
        self.burst_until = self.recovery_until = 0.0
        self.lock = asyncio.Lock()

    def rejected(self) -> float:
        now = perf_counter()
        if now >= self.recovery_until:
            self.rejections = 0
        self.rejections = min(self.rejections + 1, 10)
        delay = min(
            self.settings.message_frequency_cooldown_seconds * 2 ** (self.rejections - 1),
            self.settings.message_frequency_max_cooldown_seconds,
        )
        self.not_before = max(self.not_before, now + delay)
        self.recovery_until = max(
            self.recovery_until, now + self.settings.submission_recovery_seconds
        )
        return delay

    def successful(self) -> None:
        if perf_counter() >= self.recovery_until:
            self.rejections = 0
        # A concurrent rejection's active cooldown must not be shortened.

    def snapshot(self) -> dict:
        now = perf_counter()
        return {
            "burst_size": self.settings.submission_burst_size,
            "burst_used": self.burst_count,
            "burst_pause_seconds": self.settings.submission_burst_pause_seconds,
            "wait_seconds": round(max(0, self.not_before - now, self.burst_until - now), 3),
            "recovery_seconds_remaining": round(max(0, self.recovery_until - now), 3),
            "rejections": self.rejections,
        }

    async def wait(self, deadline: float, *, reserve: bool = False) -> None:
        try:
            await self._wait(deadline, reserve=reserve)
        except TimeoutError:
            raise GatewayError(
                "request_timeout", "Request deadline expired during account pacing.", 504
            ) from None

    async def _wait(self, deadline: float, *, reserve: bool) -> None:
        async with asyncio.timeout(max(0, deadline - perf_counter())):
            async with self.lock:
                while True:
                    now = perf_counter()
                    if now >= deadline:
                        raise GatewayError(
                            "request_timeout", "Request deadline expired before submission.", 504
                        )
                    if self.burst_until and now >= self.burst_until:
                        self.burst_count, self.burst_until = 0, 0.0
                    interval = self.settings.submission_interval_seconds
                    if now < self.recovery_until:
                        interval = max(interval, self.settings.submission_recovery_interval_seconds)
                    until = max(
                        self.not_before,
                        self.burst_until,
                        self.last_slot + interval if reserve else 0,
                    )
                    if until <= now:
                        if reserve:
                            self.last_slot = now
                            if self.settings.submission_burst_size:
                                self.burst_count += 1
                            if self.settings.submission_burst_size and (
                                self.burst_count >= self.settings.submission_burst_size
                            ):
                                self.burst_until = (
                                    now + self.settings.submission_burst_pause_seconds
                                )
                        return
                    if until >= deadline:
                        error = GatewayError(
                            "rate_limited",
                            "Account cooldown cannot fit within this request's "
                            "original deadline. Wait before another request.",
                            429,
                        )
                        error.retry_after = max(1, math.ceil(until - now))
                        raise error
                    await asyncio.sleep(until - now)
