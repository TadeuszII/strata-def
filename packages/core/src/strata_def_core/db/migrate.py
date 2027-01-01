import logging
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import URL

from strata_def_core.db.connection import load_database_url, read_required

## Environment variable with the password of the database user of the API.
DB_API_PASSWORD_ENV = "DB_API_PASSWORD"

## Name of the database user of the API.
API_ROLE = "strata_api"

## Everything the API may do, by table of the public schema. Tables that are not listed are closed.
API_PRIVILEGES = {
    "scans": ("SELECT", "INSERT", "UPDATE (status, final_at)"),
    "layer_results": ("SELECT", "INSERT"),
    "verdicts": ("SELECT", "INSERT"),
}

## Alembic settings in the repository root (/app in the image): this module sits in
## packages/core/src/strata_def_core/db/, five folders below the root.
ALEMBIC_INI = Path(__file__).resolve().parents[5] / "migrations" / "alembic.ini"

## Logger with a fixed name, because __name__ is "__main__" when the module runs as a command.
logger = logging.getLogger("strata_def_core.db.migrate")


#### Prepares the database: brings the schema up to date and sets up the user of the API.
#### Needs the environment variables DB_API_PASSWORD and those read by load_database_url; DB_USER
#### must own the database and be allowed to create roles.
#### Reads all variables before the first change, so a missing one leaves the database untouched.
#### May be run again at any time. Every error is passed on and ends the command with exit code 1.
#### Returns nothing.
def main() -> None:
    # Only this logger is set to INFO: on the root logger that level makes SQLAlchemy log all SQL.
    logging.basicConfig(format="%(levelname)s [%(name)s] %(message)s")
    logger.setLevel(logging.INFO)

    ## Password the API will log in with.
    api_password = read_required(DB_API_PASSWORD_ENV)
    ## Address of the database with the name and password of its owner.
    url = load_database_url()

    command.upgrade(Config(ALEMBIC_INI), "head")
    logger.info("Migrations applied")

    _prepare_api_role(url, api_password)
    logger.info("Database user %s prepared", API_ROLE)


#### Sets up the user of the API in one transaction.
#### Needs url: address of the migrated database with its owner; api_password: password for the
#### user of the API, not empty.
#### Saves the role and its privileges together; after an error neither of them changes.
#### Returns nothing.
def _prepare_api_role(url: URL, api_password: str) -> None:
    # psycopg is used directly, because an SQLAlchemy error would quote the SQL with the hash.
    with psycopg.connect(
        host=url.host,
        port=url.port,
        dbname=url.database,
        user=url.username,
        password=url.password,
    ) as connection:
        _save_api_role(connection, api_password)
        _set_api_privileges(connection)


#### Creates the role of the API, or updates the existing one.
#### Needs connection: open connection of a user that may create roles; api_password: password in
#### plain text, which never leaves this process.
#### Sets only LOGIN and the password, so no attribute reserved for a superuser is touched. The
#### password goes to the server as a SCRAM-SHA-256 hash. It has its own statement after LOGIN, so
#### missing rights are reported by a statement without the hash.
#### Returns nothing.
def _save_api_role(connection: psycopg.Connection, api_password: str) -> None:
    ## Name of the role, quoted for SQL.
    role = sql.Identifier(API_ROLE)
    ## Row found when the role exists on the server, None otherwise.
    existing = connection.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (API_ROLE,)
    ).fetchone()
    ## Command that fits the state of the role.
    action = sql.SQL("ALTER" if existing else "CREATE")
    connection.execute(sql.SQL("{} ROLE {} LOGIN").format(action, role))

    # The algorithm is named, because without it libpq follows the setting of the server.
    ## Salted hash in the form PostgreSQL stores.
    password_hash = connection.pgconn.encrypt_password(
        api_password.encode(), API_ROLE.encode(), b"scram-sha-256"
    ).decode()
    connection.execute(
        sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, sql.Literal(password_hash))
    )


#### Gives the role of the API exactly the privileges listed in API_PRIVILEGES.
#### Needs connection: open connection of the owner of the tables; the role must exist.
#### First takes away every privilege on all tables of the public schema, which also covers
#### privileges on single columns, and then grants the listed ones.
#### Returns nothing.
def _set_api_privileges(connection: psycopg.Connection) -> None:
    ## Name of the role, quoted for SQL.
    role = sql.Identifier(API_ROLE)
    connection.execute(
        sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {}").format(role)
    )
    connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    ### Open each listed table.
    for table, privileges in API_PRIVILEGES.items():
        connection.execute(
            sql.SQL("GRANT {} ON {} TO {}").format(
                sql.SQL(", ".join(privileges)), sql.Identifier("public", table), role
            )
        )


### The module runs as a command: prepare the database.
if __name__ == "__main__":
    main()
