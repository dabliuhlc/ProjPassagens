"""Request/response models shared by the API and the optimizer."""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class DestinationUnit(str, Enum):
    countries = "countries"
    cities = "cities"


class SearchRequest(BaseModel):
    origin: str = Field(..., description="IATA code or city name, e.g. 'OPO' or 'Porto'.")
    date_from: date = Field(..., description="Earliest departure day.")
    date_to: date = Field(..., description="Latest return day.")
    min_days: int = Field(..., ge=1, description="Minimum trip length in nights.")
    num_destinations: int = Field(
        ..., ge=1, description="How many countries/cities to visit."
    )
    unit: DestinationUnit = Field(
        DestinationUnit.countries,
        description="Whether num_destinations counts countries or cities.",
    )
    candidates: list[str] | None = Field(
        None,
        description=(
            "Optional explicit destination pool (IATA/city). If omitted, the "
            "optimizer searches the whole known dataset."
        ),
    )
    min_nights_per_stop: int = Field(
        1, ge=0, description="Minimum nights spent at each destination."
    )
    provider: str = Field("mock", description="Price provider: 'mock' or 'amadeus'.")

    @model_validator(mode="after")
    def _check_window(self) -> "SearchRequest":
        if self.date_to < self.date_from:
            raise ValueError("date_to deve ser igual ou posterior a date_from.")
        span = (self.date_to - self.date_from).days
        if self.min_days > span:
            raise ValueError(
                f"min_days ({self.min_days}) não cabe na janela de {span} dias."
            )
        return self


class FlightLeg(BaseModel):
    origin: str
    origin_city: str
    destination: str
    destination_city: str
    country: str
    date: date
    price: float


class Route(BaseModel):
    legs: list[FlightLeg]
    total_price: float
    departure_date: date
    return_date: date
    nights: int
    cities: list[str]
    countries: list[str]


class SearchResponse(BaseModel):
    request: SearchRequest
    provider: str
    best_route: Route | None
    alternatives: list[Route] = []
    message: str | None = None
