"""Amadeus Self-Service provider (stub with caching-friendly shape).

This is a ready-to-wire adapter for the Amadeus Flight Offers Search API. It is
intentionally not activated by default: the optimizer would issue many leg
queries, so a real deployment should add caching and rate limiting. Provide
credentials via the environment to enable it:

    AMADEUS_CLIENT_ID / AMADEUS_CLIENT_SECRET

Docs: https://developers.amadeus.com/self-service/category/flights
"""

from __future__ import annotations

import os
from datetime import date

from .base import FlightProvider


class AmadeusFlightProvider(FlightProvider):
    name = "amadeus"

    TOKEN_URL = "https://test.api.amadeus.com/v1/security/oauth2/token"
    SEARCH_URL = "https://test.api.amadeus.com/v2/shopping/flight-offers"

    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        self.client_id = client_id or os.getenv("AMADEUS_CLIENT_ID")
        self.client_secret = client_secret or os.getenv("AMADEUS_CLIENT_SECRET")
        if not (self.client_id and self.client_secret):
            raise RuntimeError(
                "Credenciais Amadeus ausentes: defina AMADEUS_CLIENT_ID e "
                "AMADEUS_CLIENT_SECRET para usar este provider."
            )
        self._token: str | None = None
        self._cache: dict[tuple[str, str, str], float | None] = {}

    def _get_token(self) -> str:
        import requests  # imported lazily so the base app has no hard dep

        if self._token:
            return self._token
        resp = requests.post(
            self.TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            timeout=15,
        )
        resp.raise_for_status()
        self._token = resp.json()["access_token"]
        return self._token

    def price(self, origin: str, destination: str, day: date) -> float | None:
        import requests

        cache_key = (origin, destination, day.isoformat())
        if cache_key in self._cache:
            return self._cache[cache_key]

        resp = requests.get(
            self.SEARCH_URL,
            headers={"Authorization": f"Bearer {self._get_token()}"},
            params={
                "originLocationCode": origin,
                "destinationLocationCode": destination,
                "departureDate": day.isoformat(),
                "adults": 1,
                "currencyCode": "EUR",
                "max": 1,
                "nonStop": "false",
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])
        price = float(data[0]["price"]["grandTotal"]) if data else None
        self._cache[cache_key] = price
        return price
