"""Cheapest multi-city route optimizer.

Problem
-------
Given an origin, a date window ``[date_from, date_to]``, a minimum trip length
``min_days`` and a number ``N`` of destinations to visit, choose *which*
destinations, in *which order*, on *which dates*, so that the total airfare of

    origin -> d1 -> d2 -> ... -> dN -> origin        (N + 1 legs)

is minimized, subject to:

* every leg happens inside the date window;
* at least ``min_nights_per_stop`` nights are spent at each destination;
* the whole trip lasts at least ``min_days`` nights;
* when counting *countries*, the destinations lie in distinct countries.

Approach
--------
For each possible departure day we run a Held-Karp style dynamic program over
states ``(last_city, visited_set, day)``, organised in layers by how many
destinations have been visited. Because ``N`` is small and the date window is
short, this is fast and returns the provably cheapest itinerary given the
provider's prices — not a greedy approximation.

Performance notes
-----------------
* Leg prices are precomputed once into a flat table, so the (possibly
  expensive) provider is queried at most once per city-pair/date.
* Visited cities/countries are tracked as integer **bitmasks** rather than
  ``frozenset`` — cheap to hash and combine in the hot loop.
* Between layers, **dominated states are pruned**: within one
  ``(last_city, visited)`` group, a state that arrives earlier for a
  lower-or-equal cost dominates any later/costlier one (future legs depend only
  on their own date and on ``arrival + min_nights``), so it can be dropped
  without losing optimality.
"""

from __future__ import annotations

from datetime import date, timedelta

from concurrent.futures import ThreadPoolExecutor

from .config import settings
from .data.airports import AIRPORTS, get_airport, resolve
from .models import (
    DestinationUnit,
    FlightLeg,
    Route,
    SearchRequest,
    SearchResponse,
)
from .providers import FlightProvider, get_provider

# dp state key: (last_city_index, visited_city_mask, current_day).
StateKey = tuple[int, int, date]
# dp state value: (cumulative_cost, previous_key, entering_leg_price, country_mask).
StateVal = tuple[float, "StateKey | None", float, int]


def _daterange(start: date, end: date) -> list[date]:
    days = []
    day = start
    while day <= end:
        days.append(day)
        day += timedelta(days=1)
    return days


def _candidate_pool(request: SearchRequest, origin_code: str) -> list[str]:
    """Resolve the set of destination airports to consider."""
    if request.candidates:
        pool: list[str] = []
        for token in request.candidates:
            code = resolve(token).iata
            if code != origin_code and code not in pool:
                pool.append(code)
        return pool
    origin_country = get_airport(origin_code).country
    pool = []
    for code, ap in AIRPORTS.items():
        if code == origin_code:
            continue
        # When counting countries, drop the origin's own country so the N
        # destinations are genuinely different countries.
        if request.unit == DestinationUnit.countries and ap.country == origin_country:
            continue
        pool.append(code)
    return pool


def _leg_queries(
    origin: str, pool: list[str], days: list[date]
) -> list[tuple[str, str, date]]:
    """Every (src, dst, day) leg the optimizer might price."""
    nodes = [origin] + pool
    queries = []
    for src in nodes:
        for dst in nodes:
            if src == dst:
                continue
            for day in days:
                queries.append((src, dst, day))
    return queries


def _build_price_table(
    provider: FlightProvider,
    queries: list[tuple[str, str, date]],
    workers: int,
) -> dict[tuple[str, str, date], float]:
    """Price every requested leg, in parallel for network providers.

    CPU-bound (mock) providers run serially — threads would only add overhead.
    Network providers fan out across a bounded thread pool so end-to-end latency
    is governed by throughput, not the sum of per-request round trips.
    """
    table: dict[tuple[str, str, date], float] = {}
    if provider.is_network and workers > 1:
        def fetch(q):
            return q, provider.price(*q)

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for (src, dst, day), price in ex.map(fetch, queries):
                if price is not None:
                    table[(src, dst, day)] = price
    else:
        for src, dst, day in queries:
            price = provider.price(src, dst, day)
            if price is not None:
                table[(src, dst, day)] = price
    return table


def _prune_dominated(layer: dict[StateKey, StateVal]) -> dict[StateKey, StateVal]:
    """Drop dominated states to keep the DP small without losing optimality."""
    groups: dict[tuple[int, int], list[tuple[date, StateKey, StateVal]]] = {}
    for key, val in layer.items():
        city, mask, day = key
        groups.setdefault((city, mask), []).append((day, key, val))

    kept: dict[StateKey, StateVal] = {}
    for group in groups.values():
        group.sort(key=lambda t: t[0])  # by arrival day, ascending
        best_cost = float("inf")
        for _day, key, val in group:
            if val[0] < best_cost:
                best_cost = val[0]
                kept[key] = val
    return kept


class _Result:
    __slots__ = ("end_key", "return_day", "return_price", "states")

    def __init__(self, end_key, return_day, return_price, states):
        self.end_key = end_key
        self.return_day = return_day
        self.return_price = return_price
        self.states = states


def _search_from_departure(
    ptab: dict[tuple[str, str, date], float],
    origin: str,
    pool: list[str],
    country_bit: list[int],
    n: int,
    depart_day: date,
    days_from_depart: list[date],
    min_days: int,
    min_nights: int,
    distinct_countries: bool,
) -> _Result | None:
    """Held-Karp DP for a fixed departure day. Returns the cheapest route."""
    step = timedelta(days=max(1, min_nights))
    m = len(pool)

    # states[k]: states having visited exactly k cities.
    states: list[dict[StateKey, StateVal]] = [dict() for _ in range(n + 1)]

    # Layer 1: origin -> first destination on depart_day.
    for j in range(m):
        p = ptab.get((origin, pool[j], depart_day))
        if p is not None:
            states[1][(j, 1 << j, depart_day)] = (p, None, p, country_bit[j])

    # Expand layers 1 -> 2 -> ... -> n, pruning dominated states between them.
    for k in range(1, n):
        nxt: dict[StateKey, StateVal] = {}
        for (city, mask, day), (cost, _prev, _price, cmask) in states[k].items():
            src = pool[city]
            earliest = day + step
            for j in range(m):
                bit = 1 << j
                if mask & bit:
                    continue
                cbit = country_bit[j]
                if distinct_countries and (cmask & cbit):
                    continue
                new_mask = mask | bit
                new_cmask = cmask | cbit
                dst = pool[j]
                for d2 in days_from_depart:
                    if d2 < earliest:
                        continue
                    p = ptab.get((src, dst, d2))
                    if p is None:
                        continue
                    new_cost = cost + p
                    key = (j, new_mask, d2)
                    cur = nxt.get(key)
                    if cur is None or new_cost < cur[0]:
                        nxt[key] = (new_cost, (city, mask, day), p, new_cmask)
        states[k + 1] = _prune_dominated(nxt)

    # Close the loop: from any full itinerary, fly back to origin.
    best_total = float("inf")
    best: _Result | None = None
    earliest_return = depart_day + timedelta(days=min_days)
    for (city, mask, day), (cost, _prev, _price, _cmask) in states[n].items():
        src = pool[city]
        ret_earliest = max(day + step, earliest_return)
        for d3 in days_from_depart:
            if d3 < ret_earliest:
                continue
            p = ptab.get((src, origin, d3))
            if p is None:
                continue
            total = cost + p
            if total < best_total:
                best_total = total
                best = _Result((city, mask, day), d3, p, states)
    return best


def _leg(frm: str, to: str, day: date, price: float) -> FlightLeg:
    a = get_airport(frm)
    b = get_airport(to)
    return FlightLeg(
        origin=frm,
        origin_city=a.city,
        destination=to,
        destination_city=b.city,
        country=b.country,
        date=day,
        price=price,
    )


def _reconstruct(result: _Result, origin: str, pool: list[str], depart_day: date) -> Route:
    states = result.states
    # Walk back-pointers from the end state to layer 1.
    chain: list[tuple[StateKey, StateVal]] = []
    key: StateKey | None = result.end_key
    while key is not None:
        _city, mask, _day = key
        layer_idx = bin(mask).count("1")
        val = states[layer_idx][key]
        chain.append((key, val))
        key = val[1]
    chain.reverse()

    legs: list[FlightLeg] = []
    prev_city = origin
    for (city, _mask, day), (_cost, _prev, price, _cmask) in chain:
        dest = pool[city]
        legs.append(_leg(prev_city, dest, day, price))
        prev_city = dest
    # Final leg back to origin.
    legs.append(_leg(prev_city, origin, result.return_day, result.return_price))

    cities = [leg.destination_city for leg in legs[:-1]]
    countries: list[str] = []
    for leg in legs[:-1]:
        if leg.country not in countries:
            countries.append(leg.country)
    total = round(sum(leg.price for leg in legs), 2)
    return Route(
        legs=legs,
        total_price=total,
        departure_date=depart_day,
        return_date=result.return_day,
        nights=(result.return_day - depart_day).days,
        cities=cities,
        countries=countries,
    )


def optimize(request: SearchRequest, provider: FlightProvider | None = None) -> SearchResponse:
    provider = provider or get_provider(request.provider)
    origin = resolve(request.origin).iata
    pool = _candidate_pool(request, origin)

    distinct_countries = request.unit == DestinationUnit.countries
    n = request.num_destinations

    if len(pool) < n:
        return SearchResponse(
            request=request,
            provider=provider.name,
            best_route=None,
            message=(
                f"Apenas {len(pool)} destino(s) disponível(is) para visitar "
                f"{n} — reduza a quantidade ou amplie a lista de candidatos."
            ),
        )

    days = _daterange(request.date_from, request.date_to)
    queries = _leg_queries(origin, pool, days)

    # Protect API quotas: a real provider cannot brute-force thousands of legs.
    if provider.is_network and len(queries) > settings.max_real_legs:
        return SearchResponse(
            request=request,
            provider=provider.name,
            best_route=None,
            message=(
                f"A busca exigiria {len(queries)} consultas de trecho ao provedor "
                f"'{provider.name}', acima do limite de {settings.max_real_legs}. "
                "Reduza a lista de candidatos, encurte a janela de datas ou use "
                "menos destinos. (Dica: informe 'candidates' explicitamente.)"
            ),
        )

    ptab = _build_price_table(provider, queries, settings.fetch_workers)

    # Assign each distinct country a bit so "distinct countries" is a cheap mask.
    country_index: dict[str, int] = {}
    country_bit: list[int] = []
    for code in pool:
        c = get_airport(code).country
        if c not in country_index:
            country_index[c] = len(country_index)
        country_bit.append(1 << country_index[c])

    best: Route | None = None
    found: list[Route] = []
    latest_departure = request.date_to - timedelta(days=request.min_days)
    for depart_day in days:
        if depart_day > latest_departure:
            break
        result = _search_from_departure(
            ptab,
            origin,
            pool,
            country_bit,
            n,
            depart_day,
            days,
            request.min_days,
            request.min_nights_per_stop,
            distinct_countries,
        )
        if result is None:
            continue
        route = _reconstruct(result, origin, pool, depart_day)
        found.append(route)
        if best is None or route.total_price < best.total_price:
            best = route

    if best is None:
        return SearchResponse(
            request=request,
            provider=provider.name,
            best_route=None,
            message="Nenhuma rota viável encontrada para os parâmetros informados.",
        )

    alternatives = _distinct_alternatives(found, exclude=best, limit=3)
    return SearchResponse(
        request=request,
        provider=provider.name,
        best_route=best,
        alternatives=alternatives,
    )


def _distinct_alternatives(routes: list[Route], exclude: Route, limit: int) -> list[Route]:
    """Cheapest routes whose *set of cities* differs from the best one."""
    seen = {frozenset(exclude.cities)}
    out: list[Route] = []
    for r in sorted(routes, key=lambda r: r.total_price):
        key = frozenset(r.cities)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
        if len(out) >= limit:
            break
    return out
