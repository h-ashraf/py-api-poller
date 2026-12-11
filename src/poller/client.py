"""HTTP JSON polling client with cache integration and exponential backoff."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from poller.cache import SQLiteCache
from poller.config import PollerConfig
from poller.rate_limiter import RateLimiter

RETRYABLE_HTTP_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class PollResult:
    """Outcome of a single poll request."""

    url: str
    source: str  # "cache" or "network"
    attempts: int
    cache_age_seconds: float
    payload: Any


class ApiPoller:
    """Polls JSON endpoints using SQLite caching, rate limiting, and retries."""

    def __init__(
        self,
        config: PollerConfig,
        cache: SQLiteCache | None = None,
        rate_limiter: RateLimiter | None = None,
        fetcher: Callable[[str, float], Any] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.cache = cache or SQLiteCache(config.db_path)
        self.rate_limiter = rate_limiter or RateLimiter(config.min_interval_seconds)
        self._fetcher = fetcher or self._default_http_get
        self._sleeper = sleeper

    @staticmethod
    def _default_http_get(url: str, timeout: float) -> Any:
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "py-day2-api-poller/0.1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
            return json.loads(raw_bytes.decode("utf-8"))

    def poll(self, url: str | None = None, force_refresh: bool = False) -> PollResult:
        """Fetch JSON payload from cache if fresh, otherwise poll the remote API."""
        target_url = url or self.config.url

        if not force_refresh:
            cached = self.cache.get(target_url, self.config.cache_ttl_seconds)
            if cached is not None:
                return PollResult(
                    url=target_url,
                    source="cache",
                    attempts=0,
                    cache_age_seconds=cached.age_seconds,
                    payload=cached.payload,
                )

        last_error: Exception | None = None
        total_attempts = self.config.max_retries + 1

        for attempt in range(1, total_attempts + 1):
            self.rate_limiter.wait()
            try:
                payload = self._fetcher(target_url, self.config.timeout_seconds)
                self.cache.set(target_url, payload)
                return PollResult(
                    url=target_url,
                    source="network",
                    attempts=attempt,
                    cache_age_seconds=0.0,
                    payload=payload,
                )
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in RETRYABLE_HTTP_CODES or attempt == total_attempts:
                    raise
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if attempt == total_attempts:
                    raise

            backoff = self.config.backoff_base_seconds * (2 ** (attempt - 1))
            self._sleeper(backoff)

        assert last_error is not None
        raise last_error