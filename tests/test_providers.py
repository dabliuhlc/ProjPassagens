"""Tests for pricing providers, the cache, and provider selection.

The Amadeus tests never touch the network: its HTTP session is replaced by a
fake that returns canned Flight Offers Search payloads.
"""

from datetime import date

import pytest

from app.providers import get_provider
from app.providers.cache import CachingProvider
from app.providers.mock import MockFlightProvider


# -- fake HTTP plumbing for Amadeus -------------------------------------------
class _FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeSession:
    def __init__(self, offers_by_route):
        self._offers = offers_by_route
        self.calls = 0

    def post(self, url, data=None, timeout=None):
        # Token endpoint.
        return _FakeResponse(200, {"access_token": "tok", "expires_in": 1799})

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls += 1
        key = (params["originLocationCode"], params["destinationLocationCode"])
        price = self._offers.get(key)
        if price is None:
            return _FakeResponse(200, {"data": []})
        return _FakeResponse(
            200, {"data": [{"price": {"grandTotal": f"{price:.2f}"}}]}
        )


def _make_amadeus(monkeypatch, offers):
    monkeypatch.setenv("AMADEUS_CLIENT_ID", "id")
    monkeypatch.setenv("AMADEUS_CLIENT_SECRET", "secret")
    from app.providers.amadeus import AmadeusFlightProvider

    prov = AmadeusFlightProvider(client_id="id", client_secret="secret", env="test")
    prov._session = _FakeSession(offers)
    return prov


def test_amadeus_parses_cheapest_fare(monkeypatch):
    prov = _make_amadeus(monkeypatch, {("OPO", "FCO"): 123.45})
    assert prov.price("OPO", "FCO", date(2026, 8, 1)) == 123.45
    assert prov.is_network is True


def test_amadeus_returns_none_when_no_offers(monkeypatch):
    prov = _make_amadeus(monkeypatch, {})
    assert prov.price("OPO", "ZZZ", date(2026, 8, 1)) is None


def test_amadeus_same_origin_destination_is_none(monkeypatch):
    prov = _make_amadeus(monkeypatch, {})
    assert prov.price("OPO", "OPO", date(2026, 8, 1)) is None


# -- Travelpayouts --------------------------------------------------------------
class _FakeTPSession:
    def __init__(self, prices_by_route):
        self._prices = prices_by_route
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        key = (params["origin"], params["destination"])
        price = self._prices.get(key)
        data = [{"price": price}] if price is not None else []
        return _FakeResponse(200, {"success": True, "data": data})


def _make_travelpayouts(monkeypatch, prices):
    monkeypatch.setenv("TRAVELPAYOUTS_TOKEN", "tok")
    from app.providers.travelpayouts import TravelpayoutsFlightProvider

    prov = TravelpayoutsFlightProvider(token="tok")
    prov._session = _FakeTPSession(prices)
    return prov


def test_travelpayouts_parses_price(monkeypatch):
    prov = _make_travelpayouts(monkeypatch, {("OPO", "FCO"): 87.0})
    assert prov.price("OPO", "FCO", date(2026, 8, 1)) == 87.0
    assert prov.is_network is True


def test_travelpayouts_none_when_no_data(monkeypatch):
    prov = _make_travelpayouts(monkeypatch, {})
    assert prov.price("OPO", "ZZZ", date(2026, 8, 1)) is None


def test_travelpayouts_requires_token(monkeypatch):
    monkeypatch.delenv("TRAVELPAYOUTS_TOKEN", raising=False)
    from app.providers.travelpayouts import TravelpayoutsFlightProvider

    with pytest.raises(RuntimeError):
        TravelpayoutsFlightProvider(token=None)


def test_cache_avoids_second_provider_call(tmp_path):
    class Counting(MockFlightProvider):
        is_network = True

        def __init__(self):
            super().__init__()
            self.calls = 0

        def price(self, o, d, day):
            self.calls += 1
            return super().price(o, d, day)

    inner = Counting()
    cached = CachingProvider(inner, str(tmp_path / "c.sqlite"), ttl_hours=1)
    day = date(2026, 8, 1)
    first = cached.price("OPO", "FCO", day)
    second = cached.price("OPO", "FCO", day)
    assert first == second
    assert inner.calls == 1  # second read served from cache


def test_cache_persists_none_results(tmp_path):
    class Counting(MockFlightProvider):
        is_network = True

        def __init__(self):
            super().__init__()
            self.calls = 0

        def price(self, o, d, day):
            self.calls += 1
            return None

    inner = Counting()
    cached = CachingProvider(inner, str(tmp_path / "c.sqlite"), ttl_hours=1)
    day = date(2026, 8, 1)
    assert cached.price("OPO", "FCO", day) is None
    assert cached.price("OPO", "FCO", day) is None
    assert inner.calls == 1  # "no flight" is cached too


def test_get_provider_defaults_to_mock():
    prov = get_provider("mock")
    assert prov.name == "mock"
    assert prov.is_network is False


def test_get_provider_wraps_network_provider_in_cache(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import app.providers as providers

    class FakeNet(MockFlightProvider):
        name = "amadeus"
        is_network = True

    # Force the builder to return a network provider and point the cache at tmp.
    monkeypatch.setattr(providers, "_build", lambda name: FakeNet())
    monkeypatch.setattr(
        providers,
        "settings",
        SimpleNamespace(
            cache_enabled=True,
            cache_path=str(tmp_path / "c.sqlite"),
            cache_ttl_hours=1,
            default_provider="amadeus",
        ),
    )
    prov = providers.get_provider("amadeus")
    assert prov.__class__.__name__ == "CachingProvider"
    assert prov.is_network is True
