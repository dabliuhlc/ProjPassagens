"""Flight-price providers.

`get_provider` is the single entry point used by the API layer. It picks a
provider by name, defaulting to the offline mock so the app runs with zero
configuration.
"""

from __future__ import annotations

from .base import FlightProvider
from .mock import MockFlightProvider


def get_provider(name: str = "mock") -> FlightProvider:
    name = (name or "mock").lower()
    if name == "mock":
        return MockFlightProvider()
    if name == "amadeus":
        from .amadeus import AmadeusFlightProvider

        return AmadeusFlightProvider()
    raise ValueError(f"Provider desconhecido: {name!r}")


__all__ = ["FlightProvider", "MockFlightProvider", "get_provider"]
