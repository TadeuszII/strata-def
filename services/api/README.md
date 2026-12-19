# strata-def-api

HTTP API of the system (FastAPI) — the entry point of scans. It takes an address, runs the scan
in the background (orchestrator + the "weights" judge) and returns the verdict through long
polling. Scan results are kept in the memory of the process and disappear after a restart.

## Running

From the repository root:

```bash
uv run python -m strata_def_api
```

The server listens on `API_HOST:API_PORT` (`127.0.0.1:8000` by default). The Uvicorn access log is
turned off, so the client IP address does not reach the logs. The settings (environment variables)
are described in `.env.example` in the repository root.

## Endpoints

- `POST /scan` — body `{"url": "...", "origin": "api"}` (`origin` is optional: `extension_click`,
  `interstitial`, `manual`, `api`, `collector`). The response `202` with `{"scan_id": "..."}` comes
  at once; the scan runs in the background. `422` for an address that is too long, is not an
  http/https address or is local (this computer, the local network). For `origin` = `collector`
  (a research scan) the layers from `RESEARCH_DISABLED_LAYERS` are disabled.
- `GET /scan/{scan_id}` — state of the scan: `{"scan_id", "status", "verdict"}`, where `status` is
  `queued`, `final` or `failed` (no layer gave a result; `verdict` = `null`).
  With `?wait=true` it waits for the end of the scan for at most `SCAN_TIMEOUT_S` seconds, and if
  the scan has not finished, it returns `queued`. `404` for an unknown id, `422` for an id that is
  not a UUID.
- `GET /health` — `{"status": "ok"}`.

## Example requests

```bash
curl -s -X POST http://127.0.0.1:8000/scan -H 'Content-Type: application/json' -d '{"url": "https://example.com/"}'
```

```bash
curl -s "http://127.0.0.1:8000/scan/<scan_id>?wait=true"
```
