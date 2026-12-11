# Rate-Limited API Poller & Cache (`py-api-poller`)

A zero-dependency Python CLI utility and client library that polls HTTP JSON endpoints with monotonic rate limiting, exponential backoff retries, and persistent SQLite TTL caching.

Built as **Day 2** of a 7-day Python software engineering sprint focused on resilient network I/O, local state persistence, deterministic clock injection for testing, and clean CLI design.

## Key Features

* **SQLite TTL Response Cache:** Persists serialized JSON payloads in SQLite keyed by URL alongside fetch timestamps, serving cached responses immediately when within the configured Time-To-Live (`--ttl`) window.
* **Monotonic Rate Limiting:** Uses `time.monotonic()` to enforce a minimum interval between outbound HTTP calls, preventing burst traffic and avoiding drift from system wall-clock adjustments.
* **Exponential Backoff Retries:** Automatically retries transient HTTP status codes (`429`, `500`, `502`, `503`, `504`) and network timeouts using exponential backoff ($base \times 2^{attempt - 1}$), while failing fast on permanent client errors (e.g., `404`).
* **JSON Configuration & CLI Overrides:** Supports reusable JSON configuration files (`--config`) with command-line overrides for `--url`, `--ttl`, `--db`, `--force-refresh`, and `--purge-expired`.
* **Zero Runtime Dependencies:** Built strictly with the Python 3.11+ Standard Library (`urllib.request`, `sqlite3`, `json`, `time`, `argparse`, `dataclasses`).

## Project Structure

```text
py-day2-api-poller/
├── data/
│   └── sample_config.json         # Sample JSON endpoint configuration (Open-Meteo API)
├── src/
│   └── poller/
│       ├── __init__.py
│       ├── config.py              # Dataclass configuration loader with JSON validation
│       ├── rate_limiter.py        # Monotonic interval pacing between outbound calls
│       ├── cache.py               # SQLite persistence layer with TTL expiration and purging
│       ├── client.py              # Retry-capable HTTP JSON client coordinating cache & limiter
│       └── cli.py                 # Argument parsing, error handling, and summary reporting
├── tests/
│   ├── __init__.py
│   └── test_poller.py             # Unit and integration tests using injected fake clocks/fetchers
├── .gitignore
├── pyproject.toml
└── README.md
```

## Quickstart

### 1. Clone & Set Up Virtual Environment

```bash
git clone https://github.com/<your-username>/py-day2-api-poller.git
cd py-day2-api-poller

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip pytest
```

### 2. Poll an Endpoint & Observe Caching

**First run (cache miss — fetches from network and stores in SQLite):**
```bash
PYTHONPATH=src python3 -m poller.cli \
  --config data/sample_config.json \
  --print-json
```

**Second run within TTL window (cache hit — `0` network calls):**
```bash
PYTHONPATH=src python3 -m poller.cli \
  --config data/sample_config.json
```

**Bypass fresh cache (`--force-refresh`) or purge stale entries (`--purge-expired`):**
```bash
PYTHONPATH=src python3 -m poller.cli \
  --config data/sample_config.json \
  --purge-expired \
  --force-refresh
```

## CLI Reference & Exit Codes

| Flag | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `-c, --config` | No* | — | Path to JSON configuration file. |
| `-u, --url` | No* | — | Target API URL (overrides `--config` URL if both are supplied). |
| `--ttl` | No | `300` | Cache Time-To-Live in seconds. |
| `--db` | No | `data/api_cache.db` | Path to SQLite cache database file. |
| `--force-refresh` | No | `False` | Bypass valid cache entry and poll the remote endpoint directly. |
| `--purge-expired` | No | `False` | Delete expired records from SQLite before polling. |
| `--print-json` | No | `False` | Output formatted JSON payload to `stdout`. |

*\*Either `--config` or `--url` must be provided.*

### Exit Codes

* `0`: Poll completed successfully (served from either `CACHE` or `NETWORK`).
* `1`: Network or HTTP request failed after exhausting configured retries.
* `2`: Missing or invalid configuration file, malformed JSON, or missing CLI arguments.

## Sample Output

```text
====================================================
Rate-Limited API Poller — Execution Summary
====================================================
Endpoint URL    : https://api.open-meteo.com/v1/forecast?latitude=53.48&longitude=-2.24&current_weather=true
Response Source : CACHE
Network Attempts: 0
Cache Age       : 14.32s (TTL: 120s)
SQLite Store    : data/api_cache.db
====================================================
```

## Running Tests

Execute the automated `pytest` suite (runs completely offline using injected clocks, sleepers, and HTTP fetchers):

```bash
pytest -v
```

## Engineering & Architecture Notes

1. **Monotonic vs. Wall-Clock Separation:** `RateLimiter` relies on `time.monotonic()` to guarantee non-negative elapsed intervals between requests, whereas `SQLiteCache` records `time.time()` epoch timestamps so cache expiration remains valid across separate CLI invocations and process restarts.
2. **Dependency Injection for Deterministic Testing:** `SQLiteCache`, `RateLimiter`, and `ApiPoller` accept injectable `clock`, `sleeper`, and `fetcher` callables, allowing unit tests to verify TTL boundaries, backoff curves, and retry behavior instantaneously without `time.sleep()` delays or live network calls.
3. **Selective Retry Policy:** Only transient server and throttling errors (`429`, `5xx`, timeouts) trigger retries; deterministic `4xx` errors (such as `404 Not Found`) raise immediately to avoid wasting rate-limit budget.