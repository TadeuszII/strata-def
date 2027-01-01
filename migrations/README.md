# Database migrations

The PostgreSQL schema changes only through the Alembic migrations in `versions/`. The models are in
`packages/core/src/strata_def_core/db/`; a migration never imports them, so it keeps working the same
way after they change. Run every command from the repository root.

## Database address

The address comes from environment variables. `alembic.ini` holds neither an address nor a password.

| Variable | Meaning | Default |
| --- | --- | --- |
| `DB_HOST` | host of the database server | required |
| `DB_PORT` | TCP port | `5432` |
| `DB_NAME` | database name | required |
| `DB_USER` | database user | required |
| `DB_PASSWORD` | password of that user | required |

Alembic does not read `.env` by itself. Keep the password out of the command line: put the variables
in `.env` and let uv load them with `uv run --env-file .env alembic ...`.

## Preparing a database

One command applies all migrations and sets up the database user of the API:

```bash
uv run python -m strata_def_core.db.migrate
```

It needs the variables above and one more:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DB_API_PASSWORD` | password of the user `strata_api` | required |

The command may be run again at any time. It exits with 0 on success and with another code after an
error. In docker-compose the `migrate` service runs it before the API starts.

There are two database users:

- the owner (`DB_USER`) runs the migrations and grants privileges. It must own the database and have
  `CREATEROLE`; it does not have to be a superuser,
- `strata_api` is used by the API to save and read scans. It can do only what this table lists:

| Table | Privileges of `strata_api` |
| --- | --- |
| `scans` | `SELECT`, `INSERT`, `UPDATE` of `status` and `final_at` |
| `layer_results` | `SELECT`, `INSERT` |
| `verdicts` | `SELECT`, `INSERT` |
| all other tables, also `alembic_version` | none |

It also has `USAGE` on the schema `public`. The list is `API_PRIVILEGES` in
`packages/core/src/strata_def_core/db/migrate.py`. Each run takes away all table privileges of
`strata_api` and grants the listed ones, so a privilege on a table added by hand disappears.

To change the password of the API, set a new `DB_API_PASSWORD` and run the command again. The
password is sent to the server only as a SCRAM-SHA-256 hash.

The command, not a migration, creates the user: a role belongs to the whole server and has a
password.

## Running migrations

These commands change only the schema, not the user of the API.

Create or update the schema:

```bash
uv run alembic -c migrations/alembic.ini upgrade head
```

Show the current version of the database:

```bash
uv run alembic -c migrations/alembic.ini current
```

Undo all migrations. This deletes every table with its data:

```bash
uv run alembic -c migrations/alembic.ini downgrade base
```

## Adding a migration

1. Change the models.
2. Bring a local database to `head` and generate a draft:

   ```bash
   uv run alembic -c migrations/alembic.ini revision --autogenerate -m "add example column"
   ```

3. Correct the draft by hand. Alembic does not notice changed `CHECK` constraints or conditions of
   partial indexes, and it skips a foreign key with `use_alter` inside `op.create_table`; add that key
   with `op.create_foreign_key`. Write allowed values out as text.
4. Run the tests: `uv run pytest packages/core/tests/db`.

A migration creates no accounts, passwords or other rows.
