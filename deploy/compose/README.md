# Running strata-def with docker compose

Starts three services. Run every command from the repository root.

- `postgres`: PostgreSQL 18,
- `migrate`: runs once when the database is healthy, prepares it and exits,
- `api`: the HTTP API with the `url_lexical` and `url_brand` layers; starts only after `migrate` has
  succeeded.

## Requirements

- Docker Desktop; on Windows with WSL integration turned on for your distribution
  (Settings → Resources → WSL integration).
- `docker version` and `docker compose version` work in the terminal you use.

## Prepare .env

Skip the copy if you already have a `.env` file; only add the missing `POSTGRES_*` and
`DB_API_PASSWORD` variables.

```bash
cp .env.example .env
```

Set two different passwords in `.env`. They have no defaults and compose does not start without
them. Never commit `.env`.

- `POSTGRES_PASSWORD`: owner of the database, used by `postgres` and `migrate`,
- `DB_API_PASSWORD`: database user `strata_api`, which `migrate` creates and `api` logs in with.

The `api` service gets only its own settings: `DB_HOST`, `DB_NAME`, `DB_USER` (`strata_api`) and
`DB_PASSWORD` (the value of `DB_API_PASSWORD`), never the password of the owner. Any other setting
that is missing from `.env` takes its default from the code. `API_HOST` and `API_PORT` from `.env`
are not used here: the server listens on `0.0.0.0:8000` inside the container.

## Build and start

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env up --build -d
```

`postgres` and `api` should become `healthy`, and `migrate` should show `Exited (0)`:

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env ps -a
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

Scans, layer results and verdicts are saved in the database and survive a restart of the containers.
A scan that was still running when `api` stopped is marked as `failed` at its next start.

An answer `503` means that the API works but the database does not: no scan was started and no
verdict is given. `/health` still answers `200`, because it does not ask the database. When
`postgres` is back, the API works again without a restart. The reason of a `503` is in the log of
`api`.

`api` does not start without the database: when `postgres` is stopped, start the whole system with the
`up` command above.

## Logs

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env logs api
```

## Database

The `migrate` service creates the tables and the user `strata_api`, with which the API saves and reads
scans. The command and the privileges of both users are described in
[migrations/README.md](../../migrations/README.md).

`migrate` runs again with every `up`; on a prepared database it changes nothing except the password
of `strata_api`, which it sets to the current `DB_API_PASSWORD`. After a change of that password `up`
also creates `api` again with the new value.

Read its log:

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env logs migrate
```

The `ps -a` command above shows its exit code. When it is not 0, `up` reports an error and does
not start `api`; an `api` that was already running keeps running. The data in the database stays. Read the log, remove the cause and run `up` again:

- `password authentication failed`: `POSTGRES_PASSWORD` differs from the one the data volume was
  created with (see below). Restore the old value in `.env`.
- `DB_... must be set`: the variable in `.env` is empty or holds only spaces.
- an error in a migration: the schema stays as it was before the run. Correct the migration first.

PostgreSQL uses `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` only when it creates a new
data volume. Changing them in `.env` later does not change an existing database.

## Stop

```bash
docker compose -f deploy/compose/compose.yaml --env-file .env down
```

**Warning:** `down -v` also removes the `pgdata` volume and deletes all data in the database.
