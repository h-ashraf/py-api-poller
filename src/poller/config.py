"""Configuration loader for the rate-limited API poller."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PollerConfig:
    """Runtime settings for API polling, rate limiting, and caching."""

    url: str
    cache_ttl_seconds: int = 300
    min_interval_seconds: float = 1.0
    max_retries: int = 3
    backoff_base_seconds: float = 0.5
    timeout_seconds: float = 10.0
    db_path: Path = Path("data/api_cache.db")

    @classmethod
    def from_json(cls, config_path: Path) -> PollerConfig:
        """Load configuration from a JSON file."""
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if "url" not in raw or not str(raw["url"]).strip():
            raise ValueError("Configuration file must define a non-empty 'url'.")

        return cls(
            url=str(raw["url"]).strip(),
            cache_ttl_seconds=int(raw.get("cache_ttl_seconds", 300)),
            min_interval_seconds=float(raw.get("min_interval_seconds", 1.0)),
            max_retries=int(raw.get("max_retries", 3)),
            backoff_base_seconds=float(raw.get("backoff_base_seconds", 0.5)),
            timeout_seconds=float(raw.get("timeout_seconds", 10.0)),
            db_path=Path(raw.get("db_path", "data/api_cache.db")),
        )