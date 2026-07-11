"""Amadeus Self-Service flight-price provider (real data).

Prices come from the Amadeus Flight Offers Search API. Create a free account at
https://developers.amadeus.com to obtain an API key/secret, then set:

    AMADEUS_CLIENT_ID=...
    AMADEUS_CLIENT_SECRET=...
    AMADEUS_ENV=test          # or "production"

The "test" environment is free and returns cached (but real) fares for many
routes; "production" returns live fares and requires a paid plan.

This client is safe to hammer from many threads: the OAuth token is fetched
once (with expiry) behind a lock, the HTTP session is reused, and rate-limit
(429) / transient (5xx) responses are retried with exponential backoff. Pair it
with the persistent price cache (see ``providers.cache``) to stay under quota.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta

from ..config import settings
from .base import FlightProvider


class AmadeusFlightProvider(FlightProvider):
    name = "amadeus"
    is_network = True

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        env: str | None = None,
    ):
        self.client_id = client_id or settings.amadeus_client_id
        self.client_secret = client_secret or settings.amadeus_client_secret
        if not (self.client_id and self.client_secret):
            raise RuntimeError(
                "Credenciais Amadeus ausentes: defina AMADEUS_CLIENT_ID e "
                "AMADEUS_CLIENT_SECRET (veja o .env.example)."
            )
        env = (env or settings.amadeus_env or "test").lower()
        self.base = (
            "https://api.amadeus.com"
            if env == "production"
            else "https://test.api.amadeus.com"
        )

        import requests  # imported lazily so the mock path has no hard dep

        self._session = requests.Session()
        self._token: str | None = None
        self._token_expiry = datetime.min
        self._lock = threading.Lock()

    # -- auth ---------------------------------------------------------------
    def _token_valid(self) -> bool:
        return self._token is not None and datetime.utcnow() < self._token_expiry

    def _get_token(self) -> str:
        if self._token_valid():
            return self._token  # type: ignore[return-value]
        with self._lock:
            if self._token_valid():
                return self._token  # type: ignore[return-value]
            resp = self._session.post(
                f"{self.base}/v1/security/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                },
                timeout=20,
            )
            resp.raise_for_status()
            payload = resp.json()
            self._token = payload["access_token"]
            # Refresh a minute before the real expiry to avoid races.
            ttl = int(payload.get("expires_in", 1799))
            self._token_expiry = datetime.utcnow() + timedelta(seconds=max(ttl - 60, 30))
            return self._token

    # -- pricing ------------------------------------------------------------
    def price(self, origin: str, destination: str, day: date) -> float | None:
        if origin == destination:
            return None
        return self._search_cheapest(origin, destination, day)

    def _search_cheapest(
        self, origin: str, destination: str, day: date, max_retries: int = 4
    ) -> float | None:
        import requests

        params = {
            "originLocationCode": origin,
            "destinationLocationCode": destination,
            "departureDate": day.isoformat(),
            "adults": 1,
            "currencyCode": "EUR",
            "max": 1,
            "nonStop": "false",
        }
        backoff = 1.0
        for attempt in range(max_retries):
            try:
                resp = self._session.get(
                    f"{self.base}/v2/shopping/flight-offers",
                    headers={"Authorization": f"Bearer {self._get_token()}"},
                    params=params,
                    timeout=25,
                )
            except requests.RequestException:
                if attempt == max_retries - 1:
                    raise
                time.sleep(backoff)
                backoff *= 2
                continue

            if resp.status_code == 401:
                # Token expired mid-flight: force a refresh and retry.
                self._token = None
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == max_retries - 1:
                    return None
                time.sleep(backoff)
                backoff *= 2
                continue
            if resp.status_code == 400:
                # Unknown route / no such market in the test dataset.
                return None
            resp.raise_for_status()

            data = resp.json().get("data", [])
            if not data:
                return None
            return round(float(data[0]["price"]["grandTotal"]), 2)
        return None
