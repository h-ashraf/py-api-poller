"""Command-line interface for the Rate-Limited API Poller & Cache."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

from poller.cache import SQLiteCache
from poller.client import ApiPoller
from poller.config import PollerConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="poller",
        description="Poll JSON APIs with rate limiting, exponential backoff, and SQLite TTL caching.",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        help="Path to JSON configuration file.",
    )
    parser.add_argument(
        "-u",
        "--url",
        type=str,
        default=None,
        help="Target API URL (overrides config file URL).",
    )
    parser.add_argument(
        "--ttl",
        type=int,
        default=None,
        help="Cache TTL in seconds (default: 300).",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Path to SQLite cache database (default: data/api_cache.db).",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Bypass fresh cache and fetch directly from the API.",
    )
    parser.add_argument(
        "--purge-expired",
        action="store_true",
        help="Delete expired cache rows before polling.",
    )
    parser.add_argument(
        "--print-json",
        action="store_true",
        help="Print formatted JSON payload to stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.config is not None:
            if not args.config.is_file():
                print(f"Error: Config file not found: {args.config}", file=sys.stderr)
                return 2
            base_cfg = PollerConfig.from_json(args.config)
        else:
            if not args.url:
                print("Error: Provide either --config or --url.", file=sys.stderr)
                return 2
            base_cfg = PollerConfig(url=args.url)

        config = PollerConfig(
            url=args.url or base_cfg.url,
            cache_ttl_seconds=args.ttl if args.ttl is not None else base_cfg.cache_ttl_seconds,
            min_interval_seconds=base_cfg.min_interval_seconds,
            max_retries=base_cfg.max_retries,
            backoff_base_seconds=base_cfg.backoff_base_seconds,
            timeout_seconds=base_cfg.timeout_seconds,
            db_path=args.db or base_cfg.db_path,
        )
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"Error: Invalid configuration: {exc}", file=sys.stderr)
        return 2

    cache = SQLiteCache(config.db_path)
    purged = cache.purge_expired(config.cache_ttl_seconds) if args.purge_expired else 0

    poller = ApiPoller(config=config, cache=cache)

    try:
        result = poller.poll(force_refresh=args.force_refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Error: API poll failed after retries: {exc}", file=sys.stderr)
        return 1

    print("=" * 52)
    print("Rate-Limited API Poller — Execution Summary")
    print("=" * 52)
    print(f"Endpoint URL    : {result.url}")
    print(f"Response Source : {result.source.upper()}")
    print(f"Network Attempts: {result.attempts}")
    print(f"Cache Age       : {result.cache_age_seconds:.2f}s (TTL: {config.cache_ttl_seconds}s)")
    if args.purge_expired:
        print(f"Purged Stale    : {purged} entries")
    print(f"SQLite Store    : {config.db_path}")
    print("=" * 52)

    if args.print_json:
        print(json.dumps(result.payload, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())