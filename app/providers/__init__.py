"""Flight-price providers.

`get_provider` is the single entry point used by the API and CLI layers. It
picks a provider by name, wraps network providers in the persistent price cache,
and defaults to the offline mock so the app runs with zero configuration.
"""

from __future__ import annotations

from ..config import settings
from .base import FlightProvider
from .mock import MockFlightProvider


def _build(name: str) -> FlightProvider:
    name = (name or settings.default_provider or "mock").lower()
    if name == "mock":
        return MockFlightProvider()
    if name == "amadeus":
        from .amadeus import AmadeusFlightProvider

        return AmadeusFlightProvider()
    if name == "travelpayouts":
        from .travelpayouts import TravelpayoutsFlightProvider

        return TravelpayoutsFlightProvider()
    raise ValueError(f"Provider desconhecido: {name!r}")


def get_provider(name: str | None = None) -> FlightProvider:
    provider = _build(name or settings.default_provider)
    # Cache network providers so repeat searches are instant and stay under quota.
    if settings.cache_enabled and provider.is_network:
        from .cache import CachingProvider

        return CachingProvider(
            provider, settings.cache_path, ttl_hours=settings.cache_ttl_hours
        )
    return provider


__all__ = ["FlightProvider", "MockFlightProvider", "get_provider"]
