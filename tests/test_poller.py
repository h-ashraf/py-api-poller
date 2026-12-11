"""Unit and integration tests for cache, rate limiter, retries, and CLI."""

from __future__ import annotations

import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from poller.cache import SQLiteCache
from poller.cli import main
from poller.client import ApiPoller
from poller.config import PollerConfig
from poller.rate_limiter import RateLimiter


def _make_http_error(code: int, url: str = "https://example.com/api") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"HTTP {code}", Message(), None)


def test_sqlite_cache_hit_and_ttl_expiry(tmp_path: Path) -> None:
    fake_now = [1000.0]
    cache = SQLiteCache(tmp_path / "cache.db", clock=lambda: fake_now[0])

    cache.set("https://example.com/data", {"status": "ok", "count": 42})

    # Fresh at t = 1050 (age 50s <= TTL 60s)
    fake_now[0] = 1050.0
    hit = cache.get("https://example.com/data", ttl_seconds=60)
    assert hit is not None
    assert hit.payload == {"status": "ok", "count": 42}
    assert hit.age_seconds == pytest.approx(50.0)

    # Expired at t = 1061 (age 61s > TTL 60s)
    fake_now[0] = 1061.0
    assert cache.get("https://example.com/data", ttl_seconds=60) is None


def test_rate_limiter_sleeps_remaining_interval() -> None:
    now = [10.0]
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(min_interval_seconds=2.0, clock=lambda: now[0], sleeper=fake_sleep)

    # First call does not sleep
    assert limiter.wait() == 0.0
    # Advance clock by 0.5s -> should sleep 1.5s
    now[0] += 0.5
    slept = limiter.wait()
    assert slept == pytest.approx(1.5)
    assert sleeps == [pytest.approx(1.5)]


def test_poller_serves_cached_response_without_network_call(tmp_path: Path) -> None:
    network_calls = 0

    def fake_fetcher(url: str, timeout: float) -> Any:
        nonlocal network_calls
        network_calls += 1
        return {"price": 150.25}

    cfg = PollerConfig(
        url="https://example.com/quote",
        cache_ttl_seconds=300,
        min_interval_seconds=0.0,
        db_path=tmp_path / "cache.db",
    )
    poller = ApiPoller(config=cfg, fetcher=fake_fetcher)

    first = poller.poll()
    second = poller.poll()

    assert first.source == "network"
    assert first.attempts == 1
    assert second.source == "cache"
    assert second.attempts == 0
    assert second.payload == {"price": 150.25}
    assert network_calls == 1


def test_poller_retries_transient_503_with_exponential_backoff(tmp_path: Path) -> None:
    attempts = 0
    backoff_sleeps: list[float] = []

    def flaky_fetcher(url: str, timeout: float) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise _make_http_error(503, url)
        return {"recovered": True}

    cfg = PollerConfig(
        url="https://example.com/flaky",
        min_interval_seconds=0.0,
        max_retries=3,
        backoff_base_seconds=0.5,
        db_path=tmp_path / "cache.db",
    )
    poller = ApiPoller(
        config=cfg,
        fetcher=flaky_fetcher,
        sleeper=lambda s: backoff_sleeps.append(s),
    )

    result = poller.poll()
    assert result.source == "network"
    assert result.attempts == 3
    assert result.payload == {"recovered": True}
    assert backoff_sleeps == [0.5, 1.0]


def test_poller_does_not_retry_client_404_error(tmp_path: Path) -> None:
    attempts = 0

    def not_found_fetcher(url: str, timeout: float) -> Any:
        nonlocal attempts
        attempts += 1
        raise _make_http_error(404, url)

    cfg = PollerConfig(
        url="https://example.com/missing",
        min_interval_seconds=0.0,
        max_retries=3,
        db_path=tmp_path / "cache.db",
    )
    poller = ApiPoller(config=cfg, fetcher=not_found_fetcher, sleeper=lambda _: None)

    with pytest.raises(urllib.error.HTTPError) as exc_info:
        poller.poll()

    assert exc_info.value.code == 404
    assert attempts == 1


def test_cli_missing_args_returns_exit_code_2() -> None:
    assert main([]) == 2