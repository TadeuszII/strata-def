# strata-def-api

HTTP API of the system (FastAPI) — the entry point of scans. It takes an address, runs the scan
in the background (orchestrator + the "weights" judge) and returns the verdict through long
polling. Scans, layer results and verdicts are saved in PostgreSQL and survive a restart.

Exactly one process of the API may run: only it knows which scans are running, and its start marks
every unfinished scan in the database as `failed`.

## Running

From the repository root:

```bash
uv run python -m strata_def_api
```

The server listens on `API_HOST:API_PORT` (`127.0.0.1:8000` by default). The Uvicorn access log is
turned off, so the client IP address does not reach the logs. The settings (environment variables)
are described in `.env.example` in the repository root.

The API needs a database prepared by the [migrate command](../../migrations/README.md) and does not
start without it. Its address comes from these variables:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DB_HOST` | host of the database server | required |
| `DB_PORT` | TCP port | `5432` |
| `DB_NAME` | database name | required |
| `DB_USER` | database user, `strata_api` | required |
| `DB_PASSWORD` | password of that user (the `DB_API_PASSWORD` given to the migrate command) | required |

In docker-compose they are already set; see [deploy/compose](../../deploy/compose/README.md).

## Endpoints

- `POST /scan` — body `{"url": "...", "origin": "api"}` (`origin` is optional: `extension_click`,
  `interstitial`, `manual`, `api`, `collector`). The response `202` with `{"scan_id": "..."}` comes
  at once; the scan runs in the background. `422` for an address that is too long, is not an
  http/https address, has a character the database cannot store (`U+0000`, an unpaired surrogate) or
  is local (this computer, the local network). `503` when the scan cannot be saved; it is then not
  started. For `origin` = `collector`
  (a research scan) the layers from `RESEARCH_DISABLED_LAYERS` are disabled.
- `GET /scan/{scan_id}` — state of the scan: `{"scan_id", "status", "verdict"}`, where `status` is
  `queued`, `final` or `failed` (no layer gave a result, the scan was interrupted or its result could
  not be saved; `verdict` = `null`).
  With `?wait=true` it waits for the end of the scan for at most `SCAN_TIMEOUT_S` seconds, and if
  the scan has not finished, it returns `queued`. `404` for an unknown id, `422` for an id that is
  not a UUID, `503` when the database does not work; a verdict is never given then.
- `GET /health` — `{"status": "ok"}`. It does not ask the database.

A `422` for a refused address has a text in `detail`. A `422` for a request of a wrong form (invalid
JSON, a missing or wrong field, an id that is not a UUID) has a list of errors there, each with only
`type`, `loc` and `msg`; the sent value is never repeated.

After a `503` the API works again as soon as the database does, without a restart.

## Example requests

```bash
curl -s -X POST http://127.0.0.1:8000/scan -H 'Content-Type: application/json' -d '{"url": "https://example.com/"}'
```

```bash
curl -s "http://127.0.0.1:8000/scan/<scan_id>?wait=true"
```
