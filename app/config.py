"""Application configuration, read from environment variables.

A tiny ``.env`` file is loaded (if present) so real credentials never need to
live in the code. Everything has a sensible default, so the app runs offline
with the mock provider out of the box.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no external dependency)."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # Do not clobber variables already set in the real environment.
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")


def _get_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    val = os.getenv(name)
    try:
        return int(val) if val is not None else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # Which provider to use when a request does not specify one.
    default_provider: str = os.getenv("PROVIDER", "mock")

    # Amadeus Self-Service credentials (https://developers.amadeus.com).
    amadeus_client_id: str | None = os.getenv("AMADEUS_CLIENT_ID")
    amadeus_client_secret: str | None = os.getenv("AMADEUS_CLIENT_SECRET")
    # "test" (free, cached data) or "production" (paid, live data).
    amadeus_env: str = os.getenv("AMADEUS_ENV", "test")

    # Travelpayouts / Aviasales token (free, no paid plan).
    # https://www.travelpayouts.com
    travelpayouts_token: str | None = os.getenv("TRAVELPAYOUTS_TOKEN")

    # Persistent leg-price cache (SQLite). Keeps us well under API quotas and
    # makes repeat searches instant.
    cache_enabled: bool = _get_bool("PRICE_CACHE_ENABLED", True)
    cache_path: str = os.getenv("PRICE_CACHE_PATH", str(BASE_DIR / ".price_cache.sqlite"))
    cache_ttl_hours: int = _get_int("PRICE_CACHE_TTL_HOURS", 12)

    # Parallelism for building the price table against a network provider.
    fetch_workers: int = _get_int("FETCH_WORKERS", 8)

    # Safety valve: refuse searches that would issue more than this many distinct
    # leg queries against a *real* (network) provider, to protect API quotas.
    max_real_legs: int = _get_int("MAX_REAL_LEGS", 2500)

    def amadeus_configured(self) -> bool:
        return bool(self.amadeus_client_id and self.amadeus_client_secret)

    def travelpayouts_configured(self) -> bool:
        return bool(self.travelpayouts_token)


settings = Settings()
