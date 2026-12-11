"""Monotonic rate limiter for outbound API calls."""

from __future__ import annotations

import time
from typing import Callable


class RateLimiter:
    """Enforces a minimum delay between consecutive outbound operations."""

    def __init__(
        self,
        min_interval_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval_seconds < 0:
            raise ValueError("min_interval_seconds must be >= 0")
        self.min_interval_seconds = min_interval_seconds
        self._clock = clock
        self._sleeper = sleeper
        self._last_call_at: float | None = None

    def wait(self) -> float:
        """Block until the minimum interval has elapsed. Returns actual seconds slept."""
        now = self._clock()
        if self._last_call_at is None:
            self._last_call_at = now
            return 0.0

        elapsed = now - self._last_call_at
        remaining = self.min_interval_seconds - elapsed
        if remaining > 0:
            self._sleeper(remaining)
            self._last_call_at = self._clock()
            return remaining

        self._last_call_at = now
        return 0.0