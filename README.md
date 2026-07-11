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
- **`travelpayouts`**: cliente real da API Travelpayouts/Aviasales — **grátis**
  (token gratuito, sem plano pago), feita para tarifas mais baratas cacheadas.
  Melhor encaixe para "menor preço".
- **`amadeus`**: cliente real da API Amadeus Self-Service — token OAuth com
  expiração, retry/backoff em rate-limit, sessão reutilizada. Tier `test`
  gratuito ou `production` pago. (Kiwi/Tequila, Skyscanner etc. seguem o mesmo
  contrato.)

Todos os providers de rede são envolvidos por um **cache persistente** em disco.

## Como rodar (offline, mock)

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload      # UI em http://localhost:8000
```

Ou pela linha de comando:

```bash
python -m app.cli --origin Porto --from 2026-08-01 --to 2026-08-15 \
    --min-days 7 --destinations 3
```

Ou pela API:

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

## Cenário real — **de graça** (recomendado: Travelpayouts)

Dá para rodar com preços reais **sem nenhum plano pago**. Basta um cadastro
gratuito para obter um token.

1. **Crie uma conta gratuita** em <https://www.travelpayouts.com> e copie seu
   **API token** (sem cartão, sem plano pago).
2. **Configure:**
   ```bash
   cp .env.example .env
   # edite .env:
   #   PROVIDER=travelpayouts
   #   TRAVELPAYOUTS_TOKEN=seu_token
   ```
3. **Rode uma busca real.** Com provedor de rede convém **limitar os candidatos**
   (a API tem cota); a busca "toda a Europa" faria milhares de consultas e é
   bloqueada por segurança (`MAX_REAL_LEGS`):
   ```bash
   python -m app.cli --origin Porto --from 2026-08-01 --to 2026-08-15 \
       --min-days 7 --destinations 3 --provider travelpayouts \
       --candidates Roma,Praga,Amsterda,Barcelona,Paris,Milao
   ```

### Alternativa gratuita: Amadeus (tier `test`)

Também grátis, com tarifas reais porém de cobertura de rotas mais limitada:

1. Conta gratuita em <https://developers.amadeus.com> → *My Self-Service
   Workspace* → crie um app para obter **API Key** e **API Secret**.
2. No `.env`: `PROVIDER=amadeus`, `AMADEUS_CLIENT_ID=...`,
   `AMADEUS_CLIENT_SECRET=...`, `AMADEUS_ENV=test`.
3. Rode com `--provider amadeus`. Use `AMADEUS_ENV=production` (pago) só se
   quiser tarifas ao vivo de todas as rotas.

Detalhes que tornam o cenário real prático:

- **Cache persistente** (SQLite, `.price_cache.sqlite`): cada trecho é
  consultado no máximo uma vez por TTL, então buscas repetidas são instantâneas
  e a cota é preservada. Até "nenhum voo encontrado" é cacheado.
- **Concorrência** (`FETCH_WORKERS`): os preços são buscados em paralelo, então
  a latência é limitada pela vazão, não pela soma dos round-trips.
- **Proteção de cota** (`MAX_REAL_LEGS`): buscas que estourariam o limite de
  consultas retornam uma mensagem explicativa em vez de queimar a cota.

> **Nota:** o ambiente `test` da Amadeus é gratuito e retorna tarifas reais,
> porém de um dataset em cache e com cobertura limitada de rotas — ideal para
> desenvolvimento. Para tarifas ao vivo use `AMADEUS_ENV=production` (plano pago).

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
  cli.py             # Interface de linha de comando
  config.py          # Configuração via ambiente / .env
  models.py          # Modelos de request/response (Pydantic)
  optimizer.py       # Motor de otimização de rotas (Held-Karp)
  data/airports.py   # Aeroportos/cidades + coordenadas
  providers/
    base.py          # Interface FlightProvider
    mock.py          # Preços simulados determinísticos (offline)
    travelpayouts.py # Cliente real Travelpayouts/Aviasales (grátis)
    amadeus.py       # Cliente real da Amadeus (token, retry, backoff)
    cache.py         # Cache persistente de preços (SQLite)
  static/index.html  # Interface web
tests/
  test_optimizer.py  # Motor + verificação por força bruta + guarda de cota
  test_providers.py  # Amadeus (stub HTTP), cache, seleção de provider
  test_cli.py        # Smoke da CLI
```

## Próximos passos

- Custo de hospedagem por noite (hoje otimiza só a passagem aérea) — isso muda
  quantas noites vale a pena ficar em cada cidade.
- Preferências: evitar voos noturnos, limitar número de conexões, orçamento
  máximo.
- Descoberta de destinos com API real: hoje o modo "toda a Europa" é do mock;
  com provider real convém partir de uma lista de candidatos.
