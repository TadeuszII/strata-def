# Running strata-def with docker compose

Starts two services: `api` (the HTTP API with the `url_lexical` and `url_brand` layers) and
`postgres` (PostgreSQL 18). Run every command from the repository root.

## Requirements

- Docker Desktop; on Windows with WSL integration turned on for your distribution
  (Settings → Resources → WSL integration).
- `docker version` and `docker compose version` work in the terminal you use.

## Prepare .env

Skip the copy if you already have a `.env` file; only add the missing `POSTGRES_*` variables.

```bash
cp .env.example .env
```

Set `POSTGRES_PASSWORD` in `.env`. It has no default and compose does not start without it. Never
commit `.env`.

The `api` service gets only its own settings, never the database password. A setting that is
missing from `.env` takes its default from the code. `API_HOST` and `API_PORT` from `.env` are not
used here: the server listens on `0.0.0.0:8000` inside the container.

## Build and start

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env up --build -d
```

Both services should become `healthy`:

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env ps
```

The API is published on `127.0.0.1:8000`, so only this computer can reach it. The database port is
not published.

## Check

```bash
curl -s http://127.0.0.1:8000/health
```

Start a scan; the answer holds its `scan_id`:

```bash
curl -s -X POST http://127.0.0.1:8000/scan -H 'Content-Type: application/json' -d '{"url": "https://paypal.com@evil.com/login"}'
```

Wait for the verdict:

```bash
curl -s "http://127.0.0.1:8000/scan/<scan_id>?wait=true"
```

Scans are kept in the memory of the API process and disappear when the container restarts.

## Logs

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env logs api
```

## Database

The database is empty: it has no schema yet. Alembic migrations create the tables in step C9, and
the API does not connect to the database before that.

PostgreSQL uses `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` only when it creates a new
data volume. Changing them in `.env` later does not change an existing database.

## Stop

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env down
```

**Warning:** `down -v` also removes the `pgdata` volume and deletes all data in the database.
