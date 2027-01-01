import base64
import hashlib
import hmac
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from sqlalchemy import URL, Engine, create_engine, inspect, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from strata_def_core.db import Base, LayerResultRow, Scan, VerdictRow

pytestmark = pytest.mark.db

## Name of the database user of the API.
API_ROLE = "strata_api"

## All tables after the migrations: 14 of the schema and the one of Alembic.
TABLES = {*Base.metadata.tables, "alembic_version"}

## Privileges that are checked on every table.
CHECKED_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")

## Planned privileges of the API on whole tables; every other table has none.
TABLE_PRIVILEGES = {
    "scans": {"SELECT", "INSERT"},
    "layer_results": {"SELECT", "INSERT"},
    "verdicts": {"SELECT", "INSERT"},
}

## The only columns the API may change.
UPDATABLE_COLUMNS = {("scans", "status"), ("scans", "final_at")}


#### Runs the command in a separate process, as docker-compose does.
#### Needs url: address of the database with its owner; api_password: value of DB_API_PASSWORD,
#### None to leave the variable out.
#### Returns the finished process with its exit code and its output as text.
def _migrate(url: URL, api_password: str | None) -> subprocess.CompletedProcess[str]:
    ## Environment of the process, without a DB_API_PASSWORD of the caller.
    environment = {name: value for name, value in os.environ.items() if name != "DB_API_PASSWORD"}
    environment |= {
        "DB_HOST": url.host or "",
        "DB_PORT": str(url.port or ""),
        "DB_NAME": url.database or "",
        "DB_USER": url.username or "",
        "DB_PASSWORD": str(url.password or ""),
    }
    ### A password is given, also an empty one: pass it on.
    if api_password is not None:
        environment["DB_API_PASSWORD"] = api_password
    return subprocess.run(
        [sys.executable, "-m", "strata_def_core.db.migrate"],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


#### Runs the command and checks that it succeeded.
#### Needs url and api_password as in _migrate.
#### Returns everything the command wrote.
def _migrate_successfully(url: URL, api_password: str) -> str:
    ## Finished command.
    process = _migrate(url, api_password)
    assert process.returncode == 0, process.stderr
    return process.stdout + process.stderr


#### Reads the stored password of the API role.
#### Needs engine: engine connected as a superuser.
#### Returns the text kept by the server, None when the role or its password does not exist.
def _stored_hash(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT rolpassword FROM pg_authid WHERE rolname = :role"), {"role": API_ROLE}
        ).scalar()


#### Checks whether the API role can log in.
#### Needs url: address of the database; password: password to try.
#### Returns True when the server accepts the connection, False when it refuses the password.
def _can_log_in(url: URL, password: str) -> bool:
    ### Try to connect.
    try:
        psycopg.connect(
            host=url.host, port=url.port, dbname=url.database, user=API_ROLE, password=password
        ).close()
    ### The server refused: only a wrong password counts as an answer.
    except psycopg.OperationalError as exc:
        assert "password authentication failed" in str(exc)
        return False
    return True


#### Checks whether a stored SCRAM-SHA-256 hash was made from a password.
#### Needs stored: "SCRAM-SHA-256$<iterations>:<salt>$<stored key>:<server key>"; password: ASCII
#### text.
#### Repeats the calculation of RFC 5802: the stored key is the SHA-256 of the client key.
#### Returns True when the keys are equal.
def _hash_matches(stored: str, password: str) -> bool:
    ## Parts of the hash: name of the method, settings and keys.
    _, settings, keys = stored.split("$")
    ## Number of iterations and the salt in base64.
    iterations, salt = settings.split(":")
    ## Password mixed with the salt.
    salted = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), base64.b64decode(salt), int(iterations)
    )
    ## Key that proves the knowledge of the password.
    client_key = hmac.digest(salted, b"Client Key", "sha256")
    return base64.b64encode(hashlib.sha256(client_key).digest()).decode() == keys.split(":")[0]


#### Reads what the API role may really do with the tables of the public schema.
#### Needs engine: engine of the prepared database.
#### Asks PostgreSQL for every table and column, so privileges given to everyone count too.
#### Returns the privileges on whole tables by table name, and the set of (table, column) pairs
#### the role may change.
def _privileges(engine: Engine) -> tuple[dict[str, set[str]], set[tuple[str, str]]]:
    with engine.connect() as connection:
        ## Privileges on whole tables by table name.
        tables = {
            table: {
                privilege
                for privilege in CHECKED_PRIVILEGES
                if connection.execute(
                    text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {"role": API_ROLE, "table": f"public.{table}", "privilege": privilege},
                ).scalar_one()
            }
            for table in inspect(connection).get_table_names()
        }
        ## Columns the role may change.
        columns = {
            (row.table_name, row.column_name)
            for row in connection.execute(
                text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND has_column_privilege("
                    ":role, 'public.' || table_name, column_name, 'UPDATE')"
                ),
                {"role": API_ROLE},
            )
        }
    return tables, columns


#### Checks that the API role has exactly the planned privileges.
#### Needs engine: engine of the prepared database.
#### Compares all tables, also the closed ones, and all columns that can be changed.
#### Returns nothing.
def _assert_planned_privileges(engine: Engine) -> None:
    ## Privileges read from the server.
    tables, columns = _privileges(engine)
    assert tables == {table: TABLE_PRIVILEGES.get(table, set()) for table in TABLES}
    assert columns == UPDATABLE_COLUMNS


#### Gives a new random password.
#### Needs no parameters.
#### Returns 32 characters, so a match in any output cannot be an accident.
def _new_password() -> str:
    return secrets.token_hex(16)


#### Guards the API role, which is shared by all databases of the server.
#### Needs server_url: the shared server, with a superuser.
#### Fails before any change when the role already exists, because it may be in use. Otherwise
#### drops it after the test. A fixture that creates a database must depend on this one, so the
#### database with the privileges of the role is dropped first.
#### Yields nothing.
@pytest.fixture
def free_api_role(server_url: URL) -> Iterator[None]:
    ## Engine connected to the server.
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        ## Whether the role is on the server before the test.
        exists = connection.execute(
            text("SELECT EXISTS (SELECT FROM pg_roles WHERE rolname = :role)"), {"role": API_ROLE}
        ).scalar_one()
    ### The role belongs to someone else: stop without touching it.
    if exists:
        server.dispose()
        pytest.fail(
            f"The role {API_ROLE} already exists on the test server. These tests create and drop "
            "it, so use a server without it.",
            pytrace=False,
        )
    yield
    with server.connect() as connection:
        connection.execute(text(f"DROP ROLE IF EXISTS {API_ROLE}"))
    server.dispose()


#### Gives the engine of an empty database on a server without the API role.
#### Needs free_api_role: guard of the role, which must come first; request: pytest's access to
#### fixtures, used to create empty_database only after the guard.
#### Returns the Engine; its url holds the address with the password.
@pytest.fixture
def database(free_api_role: None, request: pytest.FixtureRequest) -> Engine:
    return request.getfixturevalue("empty_database").engine


#### Gives a database that belongs to a user like the one on RDS: no superuser, only CREATEROLE.
#### Needs free_api_role: guard of the role; server_url: the shared server.
#### Creates the user and the database under random names and drops both after the test.
#### Yields the address of the database with this user.
@pytest.fixture
def limited_owner_url(free_api_role: None, server_url: URL) -> Iterator[URL]:
    ## Name of both the user and the database.
    name = f"strata_test_{secrets.token_hex(8)}"
    ## Password of the user.
    password = _new_password()
    ## Engine without transactions, because databases cannot be created or dropped inside one.
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE ROLE {name} LOGIN CREATEROLE PASSWORD '{password}'"))
    ### Create the database and lend it to the test.
    try:
        with server.connect() as connection:
            connection.execute(text(f"CREATE DATABASE {name} OWNER {name}"))
        yield server_url.set(username=name, password=password, database=name)
    ### Always drop the database and then its owner.
    finally:
        with server.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            connection.execute(text(f"DROP ROLE {name}"))
        server.dispose()


#### Checks that the command prepares an empty database.
#### Needs database: engine of the empty database.
#### Looks for all tables, the two log messages, and logs in as the API.
#### Returns nothing.
def test_empty_database_gets_schema_and_api_user(database: Engine):
    ## Password of the API.
    password = _new_password()

    ## Everything the command wrote.
    output = _migrate_successfully(database.url, password)

    assert set(inspect(database).get_table_names()) == TABLES
    assert _can_log_in(database.url, password)
    assert "Migrations applied" in output
    assert f"Database user {API_ROLE} prepared" in output


#### Checks that a second run with the same settings keeps everything.
#### Needs database: engine of the empty database; rows_class: writer of test rows.
#### Compares the tables, the privileges and a stored scan. The stored hash differs, because every
#### hash gets a new salt, but the password still works.
#### Returns nothing.
def test_second_run_changes_nothing(database: Engine, rows_class: Any):
    ## Password of the API in both runs.
    password = _new_password()
    _migrate_successfully(database.url, password)
    with Session(database) as session:
        ## Id of a scan stored between the runs.
        scan_id = rows_class(session).add(Scan).id
        session.commit()
    ## Privileges after the first run.
    privileges = _privileges(database)

    _migrate_successfully(database.url, password)

    assert set(inspect(database).get_table_names()) == TABLES
    assert _privileges(database) == privileges
    assert _can_log_in(database.url, password)
    with Session(database) as session:
        assert session.get(Scan, scan_id) is not None


#### Checks that a changed password replaces the old one.
#### Needs database: engine of the empty database.
#### The stored hash is checked on every server. Logging in is checked only when the server
#### refuses a wrong password: with the "trust" method it accepts any, so there the hash is the
#### only proof.
#### Returns nothing.
def test_new_password_replaces_the_old_one(database: Engine):
    ## Password before the change.
    old = _new_password()
    ## Password after the change.
    new = _new_password()
    _migrate_successfully(database.url, old)
    assert _hash_matches(_stored_hash(database) or "", old)

    _migrate_successfully(database.url, new)

    ## Hash stored after the change.
    stored = _stored_hash(database) or ""
    assert _hash_matches(stored, new)
    assert not _hash_matches(stored, old)
    ### The server checks passwords: try both of them.
    if not _can_log_in(database.url, _new_password()):
        assert _can_log_in(database.url, new)
        assert not _can_log_in(database.url, old)


#### Checks the privileges of the API on all 15 tables.
#### Needs database: engine of the empty database.
#### Returns nothing.
def test_api_has_exactly_the_planned_privileges(database: Engine):
    _migrate_successfully(database.url, _new_password())

    assert len(TABLES) == 15
    _assert_planned_privileges(database)


#### Checks the work of the API by doing it as the API user.
#### Needs database: engine of the empty database; rows_class: writer of test rows.
#### Writes a scan with a result and a verdict and finishes the scan; then tries four forbidden
#### statements, each in a savepoint, and expects the error "insufficient privilege".
#### Returns nothing.
def test_api_user_can_do_only_its_work(database: Engine, rows_class: Any):
    ## Password of the API.
    password = _new_password()
    _migrate_successfully(database.url, password)
    ## Engine connected as the API.
    api_engine = create_engine(database.url.set(username=API_ROLE, password=password))

    with Session(api_engine) as session:
        assert session.execute(text("SELECT current_user")).scalar_one() == API_ROLE
        ## Writer of rows that works as the API.
        rows = rows_class(session)
        ## Id of the written scan.
        scan_id = rows.add(Scan).id
        rows.add(LayerResultRow, scan_id=scan_id)
        rows.add(VerdictRow, scan_id=scan_id)
        session.execute(
            text("UPDATE scans SET status = 'final', final_at = now() WHERE id = :id"),
            {"id": scan_id},
        )
        session.commit()

        ### Try each forbidden statement.
        for statement in (
            "UPDATE scans SET url_full = 'https://example.org/'",
            "DELETE FROM scans",
            "SELECT * FROM admins",
            "CREATE TABLE public.extra (id integer)",
        ):
            with pytest.raises(ProgrammingError) as error, session.begin_nested():
                session.execute(text(statement))
            assert isinstance(error.value.orig, psycopg.errors.InsufficientPrivilege), statement
    api_engine.dispose()


#### Checks that privileges added by hand disappear in the next run.
#### Needs database: engine of the empty database.
#### Adds privileges on an open table, on one column and on closed tables.
#### Returns nothing.
def test_extra_privileges_are_taken_away(database: Engine):
    _migrate_successfully(database.url, _new_password())
    with database.begin() as connection:
        connection.execute(text(f"GRANT DELETE, UPDATE (url_full) ON scans TO {API_ROLE}"))
        connection.execute(text(f"GRANT SELECT ON admins, alembic_version TO {API_ROLE}"))
    ## Privileges after the manual change.
    tables, columns = _privileges(database)
    assert "DELETE" in tables["scans"]
    assert tables["admins"] == tables["alembic_version"] == {"SELECT"}
    assert ("scans", "url_full") in columns

    _migrate_successfully(database.url, _new_password())

    _assert_planned_privileges(database)


#### Checks that an owner without superuser rights can run the command twice.
#### Needs limited_owner_url: database of such an owner.
#### Returns nothing.
def test_owner_without_superuser_can_run_twice(limited_owner_url: URL):
    ## Engine connected as the owner.
    engine = create_engine(limited_owner_url)
    with engine.connect() as connection:
        assert connection.execute(text("SHOW is_superuser")).scalar_one() == "off"

    _migrate_successfully(limited_owner_url, _new_password())
    _migrate_successfully(limited_owner_url, _new_password())

    _assert_planned_privileges(engine)
    engine.dispose()


#### Checks that the command stops before any change when the password of the API is not given.
#### Needs database: engine of the empty database; value: text of DB_API_PASSWORD, None for a
#### missing variable.
#### Returns nothing.
@pytest.mark.parametrize("value", [None, "", "  "])
def test_missing_api_password_changes_nothing(database: Engine, value: str | None):
    ## Finished command.
    process = _migrate(database.url, value)

    assert process.returncode != 0
    assert "DB_API_PASSWORD must be set" in process.stderr
    assert inspect(database).get_table_names() == []
    assert _stored_hash(database) is None


#### Checks that the password is stored as a hash and neither of them is written out.
#### Needs database: engine of the empty database.
#### Returns nothing.
def test_password_is_stored_as_hash_and_not_logged(database: Engine):
    ## Password of the API.
    password = _new_password()

    ## Everything the command wrote.
    output = _migrate_successfully(database.url, password)

    assert (_stored_hash(database) or "").startswith("SCRAM-SHA-256$")
    assert password not in output
    assert "SCRAM-SHA-256$" not in output


#### Checks that an error ends the command with a failure and shows no password.
#### Needs limited_owner_url: database of an owner without superuser rights; server_url: the same
#### server with a superuser.
#### Takes CREATEROLE away from the owner, so the migrations pass and creating the role fails.
#### Returns nothing.
def test_error_message_has_no_password(limited_owner_url: URL, server_url: URL):
    ## Engine connected as a superuser.
    server = create_engine(server_url)
    with server.begin() as connection:
        connection.execute(text(f"ALTER ROLE {limited_owner_url.username} NOCREATEROLE"))
    server.dispose()
    ## Password of the API.
    password = _new_password()

    ## Finished command.
    process = _migrate(limited_owner_url, password)

    ## Everything the command wrote.
    output = process.stdout + process.stderr
    assert process.returncode != 0
    assert "permission denied to create role" in output
    assert password not in output
    assert str(limited_owner_url.password) not in output
    assert "SCRAM-SHA-256$" not in output
