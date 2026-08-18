from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def retry_with_backoff(
    operation: Callable[[], T],
    retries: int,
    base_delay: float,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    if retries < 0:
        raise ValueError("retries must be non-negative")
    if base_delay < 0:
        raise ValueError("base_delay must be non-negative")
    for attempt in range(retries + 1):
        try:
            return operation()
        except Exception:
            if attempt >= retries:
                raise
            sleep(base_delay * (2**attempt))
    raise RuntimeError("retry loop did not return")
