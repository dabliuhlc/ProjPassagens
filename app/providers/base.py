"""Abstract flight-price provider.

The optimizer never talks to a real API directly. It asks a `FlightProvider`
for the price of a single leg (origin -> destination on a given date). Swap the
implementation to go from mock data to a real source (Amadeus, Kiwi/Tequila,
Skyscanner, ...) without touching the optimization engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date


class FlightProvider(ABC):
    """Interface every price source must implement."""

    name: str = "abstract"
    # True for providers that hit the network (rate-limited, latency-bound). The
    # optimizer uses this to parallelize price fetching and to guard API quotas.
    is_network: bool = False

    @abstractmethod
    def price(self, origin: str, destination: str, day: date) -> float | None:
        """Return the cheapest fare (in EUR) for a one-way leg on `day`.

        Return ``None`` when no flight exists for that pair/date.
        """
        raise NotImplementedError

    def supports(self, origin: str, destination: str) -> bool:
        """Whether this provider can price the given city pair at all."""
        return True
