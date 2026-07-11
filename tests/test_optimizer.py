"""Tests for the route optimizer and mock pricing."""

from datetime import date

import pytest

from app.models import DestinationUnit, SearchRequest
from app.optimizer import optimize
from app.providers.mock import MockFlightProvider


def make_request(**kwargs) -> SearchRequest:
    base = dict(
        origin="OPO",
        date_from=date(2026, 8, 1),
        date_to=date(2026, 8, 15),
        min_days=7,
        num_destinations=3,
        unit=DestinationUnit.countries,
        provider="mock",
    )
    base.update(kwargs)
    return SearchRequest(**base)


def test_finds_a_route_for_the_example():
    resp = optimize(make_request())
    assert resp.best_route is not None
    route = resp.best_route
    # origin -> d1 -> d2 -> d3 -> origin  => 4 legs
    assert len(route.legs) == 4
    assert len(route.cities) == 3
    assert route.nights >= 7


def test_distinct_countries_enforced():
    resp = optimize(make_request(num_destinations=3, unit=DestinationUnit.countries))
    countries = resp.best_route.countries
    assert len(countries) == len(set(countries)) == 3


def test_total_price_matches_sum_of_legs():
    route = optimize(make_request()).best_route
    assert route.total_price == pytest.approx(
        round(sum(leg.price for leg in route.legs), 2)
    )


def test_first_leg_departs_from_origin_and_last_returns():
    route = optimize(make_request()).best_route
    assert route.legs[0].origin == "OPO"
    assert route.legs[-1].destination == "OPO"


def test_min_days_respected():
    route = optimize(make_request(min_days=10)).best_route
    assert route.nights >= 10


def test_legs_are_chronological_and_chained():
    route = optimize(make_request()).best_route
    for a, b in zip(route.legs, route.legs[1:]):
        assert a.destination == b.origin  # chained
        assert a.date <= b.date  # non-decreasing in time


def test_explicit_candidates_are_respected():
    resp = optimize(
        make_request(
            candidates=["Roma", "Praga", "Amsterdã"],
            unit=DestinationUnit.cities,
        )
    )
    cities = set(resp.best_route.cities)
    assert cities == {"Roma", "Praga", "Amsterdã"}


def test_optimizer_picks_the_cheapest_ordering():
    """Brute-check: the returned price is the min over all orderings/dates
    for a small explicit 2-city problem."""
    req = make_request(
        num_destinations=2,
        min_days=3,
        candidates=["FCO", "CDG"],
        unit=DestinationUnit.cities,
        date_from=date(2026, 8, 1),
        date_to=date(2026, 8, 6),
        min_nights_per_stop=1,
    )
    resp = optimize(req)
    best = resp.best_route.total_price

    # Independent brute force over the same search space.
    provider = MockFlightProvider()
    from datetime import timedelta

    cities = ["FCO", "CDG"]
    origin = "OPO"
    start, end = date(2026, 8, 1), date(2026, 8, 6)
    min_days = 3
    brute = float("inf")

    def days(a, b):
        d = a
        while d <= b:
            yield d
            d += timedelta(days=1)

    for d0 in days(start, end):
        for order in ([cities[0], cities[1]], [cities[1], cities[0]]):
            for d1 in days(d0 + timedelta(days=1), end):
                for d2 in days(d1 + timedelta(days=1), end):
                    if (d2 - d0).days < min_days:
                        # d2 is the return day
                        pass
                    p0 = provider.price(origin, order[0], d0)
                    p1 = provider.price(order[0], order[1], d1)
                    p2 = provider.price(order[1], origin, d2)
                    if None in (p0, p1, p2):
                        continue
                    if (d2 - d0).days < min_days:
                        continue
                    brute = min(brute, round(p0 + p1 + p2, 2))
    assert best == pytest.approx(brute)


def test_infeasible_when_not_enough_destinations():
    resp = optimize(
        make_request(
            num_destinations=5,
            candidates=["FCO", "CDG"],
            unit=DestinationUnit.cities,
        )
    )
    assert resp.best_route is None
    assert "disponível" in (resp.message or "")


def test_min_days_larger_than_window_rejected():
    with pytest.raises(ValueError):
        make_request(min_days=30)  # window is 14 days


def test_network_provider_leg_guard_triggers():
    """A network provider must not brute-force the whole dataset."""
    from app.providers.mock import MockFlightProvider

    class FakeNet(MockFlightProvider):
        name = "amadeus"
        is_network = True

    # Full-Europe pool over a 14-day window is far above the default cap.
    resp = optimize(make_request(), provider=FakeNet())
    assert resp.best_route is None
    assert "consultas de trecho" in (resp.message or "")


def test_network_provider_ok_with_small_candidate_set():
    from app.providers.mock import MockFlightProvider

    class FakeNet(MockFlightProvider):
        name = "amadeus"
        is_network = True

    resp = optimize(
        make_request(
            candidates=["Roma", "Praga", "Amsterdã", "Barcelona"],
            unit=DestinationUnit.cities,
        ),
        provider=FakeNet(),
    )
    assert resp.best_route is not None
    assert len(resp.best_route.cities) == 3
