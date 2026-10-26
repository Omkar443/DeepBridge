"""One cooperative submission/cooldown clock per browser account, never a bypass."""

import asyncio
import json
import logging
import math
from pathlib import Path
from time import perf_counter, time

from app.cli.files import write_text
from app.config import Settings
from app.errors import GatewayError


class SubmissionThrottle:
    def __init__(self, settings: Settings, state_path: Path | None = None):
        self.settings = settings
        self.not_before = self.last_slot = 0.0
        self.rejections = 0
        self.burst_count = 0
        self.burst_until = self.recovery_until = 0.0
        self.lock = asyncio.Lock()
        self.state_path = state_path
        self.persistence_error = False
        if state_path is not None:
            self._restore()

    def _restore(self):
        try:
            if not self.state_path.exists():
                return
            if self.state_path.stat().st_size > 4096:
                raise ValueError("Oversized pacing state")
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            fields = {
                "wall",
                "monotonic",
                "cooldown",
                "recovery",
                "slot_age",
                "burst_used",
                "rejections",
            }
            if (
                not isinstance(data, dict)
                or set(data) != fields
                or any(
                    type(v) not in (int, float) or not math.isfinite(v) or v < 0
                    for v in data.values()
                )
                or any(data[k] > 86400 for k in ("cooldown", "recovery", "slot_age"))
                or data["burst_used"] > 100
                or data["rejections"] > 10
            ):
                raise ValueError("Invalid pacing state")
            now = perf_counter()
            elapsed = max(0, min(time() - data["wall"], now - data["monotonic"]))
            self.not_before = now + max(0, data["cooldown"] - elapsed)
            self.recovery_until = now + max(0, data["recovery"] - elapsed)
            self.last_slot = now - data["slot_age"] - elapsed
            self.burst_count, self.rejections = int(data["burst_used"]), int(data["rejections"])
            if self.burst_count >= self.settings.submission_burst_size > 0:
                self.burst_until = self.not_before
        except (OSError, ValueError, TypeError):
            now = perf_counter()
            self.not_before = now + self.settings.message_frequency_max_cooldown_seconds
            self.recovery_until = now + self.settings.submission_recovery_seconds
            logging.getLogger("gateway").warning("pacing_state_unavailable_conservative_wait")

    def _persist(self, *, strict=False):
        if self.state_path is None:
            return
        now = perf_counter()
        try:
            write_text(
                self.state_path,
                json.dumps(
                    {
                        "wall": time(),
                        "monotonic": now,
                        "cooldown": max(0, self.not_before - now, self.burst_until - now),
                        "recovery": max(0, self.recovery_until - now),
                        "slot_age": min(86400, max(0, now - self.last_slot)),
                        "burst_used": self.burst_count,
                        "rejections": self.rejections,
                    }
                ),
            )
            self.persistence_error = False
        except OSError:
            self.persistence_error = True
            logging.getLogger("gateway").warning("pacing_state_write_failed")
            if strict:
                raise GatewayError(
                    "pacing_storage_unavailable",
                    "Account pacing could not be persisted; no prompt was sent.",
                    507,
                ) from None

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
        self._persist()
        return delay

    def successful(self) -> None:
        if perf_counter() >= self.recovery_until:
            self.rejections = 0
        self._persist()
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
            "persistence_error": self.persistence_error,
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
                            self._persist(strict=True)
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
