from collections import deque
from time import perf_counter


class Metrics:
    def __init__(self) -> None:
        self.started = perf_counter()
        self.total = self.successful = self.failed = self.restarts = 0
        self.samples: deque[dict] = deque(maxlen=100)

    def record(self, timings: dict, successful: bool) -> None:
        self.successful += int(successful)
        self.failed += int(not successful)
        self.samples.append(dict(timings))

    def snapshot(self) -> dict:
        return {
            "total": self.total,
            "successful": self.successful,
            "failed": self.failed,
            "worker_restarts": self.restarts,
            "recent_timings_ms": list(self.samples),
        }
