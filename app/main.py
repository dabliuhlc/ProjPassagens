"""FastAPI application exposing the route optimizer."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .data.airports import AIRPORTS
from .models import SearchRequest, SearchResponse
from .optimizer import optimize

app = FastAPI(
    title="ProjPassagens",
    description="Buscador de rotas multi-cidade no menor preço.",
    version="0.1.0",
)

STATIC_DIR = Path(__file__).parent / "static"


@app.get("/api/airports")
def list_airports():
    """Available airports/cities the optimizer can route through."""
    return [
        {"iata": a.iata, "city": a.city, "country": a.country}
        for a in sorted(AIRPORTS.values(), key=lambda a: (a.country, a.city))
    ]


@app.post("/api/search", response_model=SearchResponse)
def search(request: SearchRequest) -> SearchResponse:
    try:
        return optimize(request)
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/")
def index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="UI não encontrada.")


# Serve the rest of the static assets (if any) under /static.
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
