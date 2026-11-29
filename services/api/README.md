# strata-def-api

API HTTP systemu (FastAPI) — punkt wejścia skanów. Przyjmuje adres, uruchamia skan w tle
(orkiestrator + sędzia „wagi”) i oddaje werdykt przez long polling. Wyniki skanów są
trzymane w pamięci procesu i znikają po restarcie.

## Uruchomienie

Z korzenia repo:

```bash
uv run python -m strata_def_api
```

Serwer słucha na `API_HOST:API_PORT` (domyślnie `127.0.0.1:8000`). Log dostępu Uvicorna jest
wyłączony, więc adres IP klienta nie trafia do logów. Ustawienia (zmienne środowiskowe)
opisuje `.env.example` w korzeniu repo.

## Endpointy

- `POST /scan` — body `{"url": "...", "origin": "api"}` (`origin` opcjonalne: `extension_click`,
  `interstitial`, `manual`, `api`, `collector`). Odpowiedź `202` z `{"scan_id": "..."}` od razu;
  skan działa w tle. `422` dla adresu za długiego, niebędącego adresem http/https albo lokalnego
  (ten komputer, sieć lokalna). Dla `origin` = `collector` (skan badawczy) wyłączane są warstwy
  z `RESEARCH_DISABLED_LAYERS`.
- `GET /scan/{scan_id}` — stan skanu: `{"scan_id", "status", "verdict"}`, gdzie `status` to
  `queued`, `final` albo `failed` (żadna warstwa nie dała wyniku; `verdict` = `null`).
  Z `?wait=true` czeka na koniec skanu najdłużej `SCAN_TIMEOUT_S` sekund, a jeśli skan nie
  skończył, zwraca `queued`. `404` dla nieznanego id, `422` dla id niebędącego UUID.
- `GET /health` — `{"status": "ok"}`.

## Przykładowe zapytania

```bash
curl -s -X POST http://127.0.0.1:8000/scan -H 'Content-Type: application/json' -d '{"url": "https://example.com/"}'
```

```bash
curl -s "http://127.0.0.1:8000/scan/<scan_id>?wait=true"
```
