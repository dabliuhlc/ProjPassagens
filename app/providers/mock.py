"""Deterministic mock flight-price provider.

Fares are synthesized from great-circle distance plus seasonal, weekday and
per-date variation. The variation is *deterministic* (seeded by the leg and
date) so the same query always yields the same result — which makes the
optimizer's choices reproducible and testable, while still rewarding it for
picking cheaper days.
"""

from __future__ import annotations

import hashlib
import math
from datetime import date

from ..data.airports import get_airport
from .base import FlightProvider


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _unit_noise(origin: str, destination: str, day: date) -> float:
    """A stable pseudo-random value in [0, 1) for this leg+date."""
    key = f"{origin}->{destination}@{day.isoformat()}".encode()
    digest = hashlib.sha256(key).digest()
    # Use 4 bytes as an integer, normalize.
    n = int.from_bytes(digest[:4], "big")
    return n / 0xFFFFFFFF


class MockFlightProvider(FlightProvider):
    name = "mock"

    def __init__(self, base_fare: float = 28.0, per_km: float = 0.075):
        self.base_fare = base_fare
        self.per_km = per_km

    def price(self, origin: str, destination: str, day: date) -> float | None:
        if origin == destination:
            return None
        a = get_airport(origin)
        b = get_airport(destination)
        dist = _haversine_km(a.lat, a.lon, b.lat, b.lon)

        fare = self.base_fare + self.per_km * dist

        # Weekend departures are pricier (Fri=4, Sat=5, Sun=6).
        if day.weekday() >= 4:
            fare *= 1.22

        # Peak summer months cost more.
        if day.month in (7, 8):
            fare *= 1.15
        elif day.month in (6, 9, 12):
            fare *= 1.07

        # Per-date demand swing: +/- 35%.
        fare *= 0.65 + 0.70 * _unit_noise(origin, destination, day)

        return round(fare, 2)
