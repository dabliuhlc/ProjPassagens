"""Travelpayouts (Aviasales) flight-price provider — free tier.

Travelpayouts exposes a free "Data API" built around *cheapest cached fares*,
which is a natural fit for this app. Create a free account at
https://www.travelpayouts.com to get an API token (no paid plan, no card), then
set:

    PROVIDER=travelpayouts
    TRAVELPAYOUTS_TOKEN=...

Notes / trade-offs of the free tier:
* Prices are the cheapest *cached* fares Travelpayouts has seen for a route on a
  date — not a live booking quote. Great for "where is it cheapest to go", which
  is exactly what this optimizer answers.
* Coverage is broad but a given date/route may simply have no cached fare, in
  which case this provider returns ``None`` and the optimizer routes around it.

Docs: https://support.travelpayouts.com/hc/en-us/articles/203956163
"""

from __future__ import annotations

import time
from datetime import date

from ..config import settings
from .base import FlightProvider

_ENDPOINT = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


class TravelpayoutsFlightProvider(FlightProvider):
    name = "travelpayouts"
    is_network = True

    def __init__(self, token: str | None = None, currency: str = "eur"):
        self.token = token or settings.travelpayouts_token
        if not self.token:
            raise RuntimeError(
                "Token Travelpayouts ausente: defina TRAVELPAYOUTS_TOKEN "
                "(veja o .env.example)."
            )
        self.currency = currency

        import requests  # lazy import so the mock path has no hard dep

        self._session = requests.Session()

    def price(self, origin: str, destination: str, day: date) -> float | None:
        if origin == destination:
            return None
        return self._cheapest(origin, destination, day)

    def _cheapest(
        self, origin: str, destination: str, day: date, max_retries: int = 4
    ) -> float | None:
        import requests

        params = {
            "origin": origin,
            "destination": destination,
            "departure_at": day.isoformat(),
            "one_way": "true",
            "direct": "false",
            "currency": self.currency,
            "sorting": "price",
            "limit": 1,
            "token": self.token,
        }
        backoff = 1.0
        for attempt in range(max_retries):
            try:
                resp = self._session.get(_ENDPOINT, params=params, timeout=25)
            except requests.RequestException:
                if attempt == max_retries - 1:
                    raise
                time.sleep(backoff)
                backoff *= 2
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == max_retries - 1:
                    return None
                time.sleep(backoff)
                backoff *= 2
                continue
            resp.raise_for_status()

            payload = resp.json()
            data = payload.get("data") or []
            if not data:
                return None
            price = data[0].get("price")
            return round(float(price), 2) if price is not None else None
        return None
