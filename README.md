# ✈ ProjPassagens

Buscador de **rotas multi-cidade no menor preço** — estilo Skyscanner, porém
mais inteligente: em vez de precificar uma rota que você já escolheu, ele
**decide quais destinos visitar, em que ordem e em quais datas** para minimizar
o custo total da viagem.

## A ideia

Você informa:

| Entrada | Exemplo |
|---|---|
| Origem | Porto |
| Janela de datas | 01/08 a 15/08 |
| Mínimo de dias de viagem | 7 |
| Quantidade de destinos | 3 países |

E o app retorna a **rota mais barata**:

```
Porto → Roma → Praga → Amsterdã → Porto     € 312,40
```

com o preço de cada trecho e as datas de cada voo.

## Por que é "mais inteligente"

O núcleo é um **otimizador** (`app/optimizer.py`) que resolve uma variante do
Problema do Caixeiro-Viajante com janelas de tempo, via **programação dinâmica
estilo Held-Karp**. Para cada dia de partida possível ele explora, de forma
exata, todas as combinações de:

- **quais** cidades visitar (dentre um conjunto de candidatos),
- em **qual ordem**,
- em **quais datas** cada trecho,

respeitando as restrições (mínimo de dias, mínimo de noites por parada,
países distintos) e devolve o custo **comprovadamente mínimo** dado o provedor
de preços — não uma aproximação gulosa.

## Arquitetura de preços plugável

O otimizador nunca fala com uma API real diretamente: ele pede o preço de um
trecho a um `FlightProvider` (`app/providers/`).

- **`mock`** (padrão): preços determinísticos sintetizados a partir de
  distância geográfica, dia da semana e sazonalidade. Roda 100% offline.
- **`amadeus`**: adaptador pronto para a API Amadeus Self-Service. Basta
  definir `AMADEUS_CLIENT_ID` e `AMADEUS_CLIENT_SECRET` e escolher
  `provider: "amadeus"` na busca. (Kiwi/Tequila, Skyscanner etc. seguem o mesmo
  contrato.)

## Como rodar

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abra <http://localhost:8000> para a interface web, ou chame a API:

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
        "origin": "Porto",
        "date_from": "2026-08-01",
        "date_to": "2026-08-15",
        "min_days": 7,
        "num_destinations": 3,
        "unit": "countries"
      }'
```

## Testes

```bash
pytest
```

Os testes incluem uma verificação por **força bruta** que confirma que o
otimizador realmente encontra o custo mínimo em um caso pequeno.

## Estrutura

```
app/
  main.py            # API FastAPI + serve a UI
  models.py          # Modelos de request/response (Pydantic)
  optimizer.py       # Motor de otimização de rotas (Held-Karp)
  data/airports.py   # Aeroportos/cidades + coordenadas
  providers/         # Fontes de preço plugáveis (mock, amadeus)
  static/index.html  # Interface web
tests/
  test_optimizer.py
```

## Próximos passos

- Cache e rate-limiting no provider real (o otimizador faz muitas consultas de
  trecho).
- Custo de hospedagem por noite (hoje otimiza só a passagem aérea).
- Preferências: evitar voos noturnos, limitar número de conexões, orçamento
  máximo.
