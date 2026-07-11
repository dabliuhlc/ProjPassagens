"""Curated airport/city dataset.

Each entry maps an IATA code to a city, country and geographic coordinates.
Coordinates are used by the mock pricing provider to estimate great-circle
distances (and therefore plausible fares). Extend this list freely; the
optimizer only ever considers airports that appear here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Airport:
    iata: str
    city: str
    country: str
    lat: float
    lon: float


# A spread of European hubs plus a few intercontinental options.
_AIRPORTS = [
    Airport("OPO", "Porto", "Portugal", 41.2481, -8.6814),
    Airport("LIS", "Lisboa", "Portugal", 38.7742, -9.1342),
    Airport("MAD", "Madri", "Espanha", 40.4936, -3.5668),
    Airport("BCN", "Barcelona", "Espanha", 41.2974, 2.0833),
    Airport("CDG", "Paris", "França", 49.0097, 2.5479),
    Airport("LYS", "Lyon", "França", 45.7256, 5.0811),
    Airport("LHR", "Londres", "Reino Unido", 51.4700, -0.4543),
    Airport("DUB", "Dublin", "Irlanda", 53.4213, -6.2701),
    Airport("AMS", "Amsterdã", "Holanda", 52.3105, 4.7683),
    Airport("BRU", "Bruxelas", "Bélgica", 50.9014, 4.4844),
    Airport("FRA", "Frankfurt", "Alemanha", 50.0379, 8.5622),
    Airport("BER", "Berlim", "Alemanha", 52.3667, 13.5033),
    Airport("MUC", "Munique", "Alemanha", 48.3538, 11.7861),
    Airport("ZRH", "Zurique", "Suíça", 47.4647, 8.5492),
    Airport("VIE", "Viena", "Áustria", 48.1103, 16.5697),
    Airport("PRG", "Praga", "Tchéquia", 50.1008, 14.2600),
    Airport("FCO", "Roma", "Itália", 41.8003, 12.2389),
    Airport("MXP", "Milão", "Itália", 45.6306, 8.7281),
    Airport("VCE", "Veneza", "Itália", 45.5053, 12.3519),
    Airport("ATH", "Atenas", "Grécia", 37.9364, 23.9445),
    Airport("CPH", "Copenhague", "Dinamarca", 55.6180, 12.6508),
    Airport("ARN", "Estocolmo", "Suécia", 59.6519, 17.9186),
    Airport("OSL", "Oslo", "Noruega", 60.1939, 11.1004),
    Airport("WAW", "Varsóvia", "Polônia", 52.1657, 20.9671),
    Airport("BUD", "Budapeste", "Hungria", 47.4369, 19.2556),
    Airport("IST", "Istambul", "Turquia", 41.2753, 28.7519),
    Airport("LIS2", "Faro", "Portugal", 37.0144, -7.9659),  # kept distinct city, same country
    Airport("JFK", "Nova York", "Estados Unidos", 40.6413, -73.7781),
    Airport("GRU", "São Paulo", "Brasil", -23.4356, -46.4731),
    Airport("MAR", "Marrakech", "Marrocos", 31.6069, -8.0363),
]

AIRPORTS = {a.iata: a for a in _AIRPORTS}


def get_airport(iata: str) -> Airport:
    code = iata.strip().upper()
    if code not in AIRPORTS:
        raise KeyError(f"Aeroporto/cidade desconhecido: {iata!r}")
    return AIRPORTS[code]


def find_by_city(name: str) -> Airport | None:
    """Best-effort lookup by city name (case/accent-insensitive-ish)."""
    target = name.strip().lower()
    for a in AIRPORTS.values():
        if a.city.lower() == target:
            return a
    return None


def resolve(token: str) -> Airport:
    """Resolve a user token that may be an IATA code or a city name."""
    token = token.strip()
    up = token.upper()
    if up in AIRPORTS:
        return AIRPORTS[up]
    found = find_by_city(token)
    if found is None:
        raise KeyError(f"Não encontrei origem/destino: {token!r}")
    return found
