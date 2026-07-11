"""Command-line interface for the route optimizer.

Examples
--------
    # Offline mock (default):
    python -m app.cli --origin Porto --from 2026-08-01 --to 2026-08-15 \
        --min-days 7 --destinations 3

    # Real prices (needs Amadeus credentials in the environment / .env):
    python -m app.cli --origin Porto --from 2026-08-01 --to 2026-08-15 \
        --min-days 7 --destinations 3 --provider amadeus \
        --candidates Roma,Praga,Amsterda,Barcelona,Paris
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date

from .models import DestinationUnit, SearchRequest
from .optimizer import optimize


def _parse_date(s: str) -> date:
    return date.fromisoformat(s)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="projpassagens",
        description="Encontra a rota multi-cidade mais barata.",
    )
    p.add_argument("--origin", required=True, help="Cidade ou código IATA de origem.")
    p.add_argument("--from", dest="date_from", required=True, type=_parse_date,
                   help="Data inicial (YYYY-MM-DD).")
    p.add_argument("--to", dest="date_to", required=True, type=_parse_date,
                   help="Data final (YYYY-MM-DD).")
    p.add_argument("--min-days", type=int, required=True, help="Mínimo de dias de viagem.")
    p.add_argument("--destinations", type=int, required=True,
                   help="Quantidade de destinos a visitar.")
    p.add_argument("--unit", choices=["countries", "cities"], default="countries",
                   help="Contar destinos por países (distintos) ou cidades.")
    p.add_argument("--candidates", default=None,
                   help="Lista de candidatos separada por vírgula (opcional).")
    p.add_argument("--min-nights", type=int, default=1,
                   help="Mínimo de noites por parada.")
    p.add_argument("--provider", default="mock", help="Provedor de preços: mock | amadeus.")
    return p


def render(resp) -> str:
    if resp.best_route is None:
        return f"Nenhuma rota encontrada. {resp.message or ''}".strip()
    r = resp.best_route
    lines = [
        f"Melhor rota (provedor: {resp.provider})",
        "=" * 46,
    ]
    for leg in r.legs:
        lines.append(
            f"  {leg.date.isoformat()}  {leg.origin_city:<14} -> "
            f"{leg.destination_city:<14} € {leg.price:>8.2f}"
        )
    lines.append("-" * 46)
    lines.append(f"  Total: € {r.total_price:.2f}  |  {r.nights} noites  |  "
                 f"países: {', '.join(r.countries)}")
    if resp.alternatives:
        lines.append("\nAlternativas:")
        for alt in resp.alternatives:
            lines.append(f"  € {alt.total_price:>8.2f}  {' • '.join(alt.cities)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    candidates = (
        [c.strip() for c in args.candidates.split(",") if c.strip()]
        if args.candidates
        else None
    )
    try:
        request = SearchRequest(
            origin=args.origin,
            date_from=args.date_from,
            date_to=args.date_to,
            min_days=args.min_days,
            num_destinations=args.destinations,
            unit=DestinationUnit(args.unit),
            candidates=candidates,
            min_nights_per_stop=args.min_nights,
            provider=args.provider,
        )
    except ValueError as exc:
        print(f"Entrada inválida: {exc}", file=sys.stderr)
        return 2

    start = time.time()
    resp = optimize(request)
    elapsed = time.time() - start
    print(render(resp))
    print(f"\n(busca em {elapsed:.1f}s)")
    return 0 if resp.best_route else 1


if __name__ == "__main__":
    raise SystemExit(main())
