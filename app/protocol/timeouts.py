"""Transport must outlive all buffered work within the gateway turn deadline."""

import math


def transport_timeout_ms(request_seconds: float) -> int:
    return max(240_000, math.ceil((request_seconds + 30) * 1000))
