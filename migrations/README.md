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

## Running migrations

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
