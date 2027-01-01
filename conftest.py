import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from functools import partial
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from docker.errors import DockerException
from sqlalchemy import URL, Engine, create_engine, make_url, text
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.config import testcontainers_config

# Fixtures of the database shared by the tests of the packages, the services and the whole system.

## Environment variable with the address of a server to use instead of a container.
TEST_DATABASE_URL_ENV = "TEST_DATABASE_URL"

## Alembic settings of the repository.
ALEMBIC_INI = Path(__file__).parent / "migrations" / "alembic.ini"

## Name of the database user of the API.
API_ROLE = "strata_api"


#### Starts a PostgreSQL 18 container for the duration of a with block.
#### Needs a running Docker.
#### Publishes the port only on 127.0.0.1 under a free number and turns off Ryuk, the helper
#### container of testcontainers; the container is removed when the block ends, also after an
#### error.
#### Yields the address of the server with its default database.
@contextmanager
def _postgres_container() -> Iterator[URL]:
    testcontainers_config.ryuk_disabled = True
    ## Container that is not started yet.
    container = PostgresContainer(
        "postgres:18", username="test", password="test", dbname="test", driver="psycopg"
    )
    # A host address without a port number lets Docker choose a free port.
    container.ports = {"5432/tcp": ("127.0.0.1",)}
    with container:
        yield make_url(container.get_connection_url(host="127.0.0.1"))


#### Gives the address of the PostgreSQL server shared by the whole test session.
#### Needs TEST_DATABASE_URL, or a running Docker when it is not set.
#### Uses the named server, or starts a container and removes it after the session. Without
#### either, every test that needs the database ends with an error that says what to do.
#### Yields the address of the server with an existing database.
@pytest.fixture(scope="session")
def server_url() -> Iterator[URL]:
    ## Address given by the user, "" when not set.
    given_url = os.environ.get(TEST_DATABASE_URL_ENV, "").strip()
    ### A server is given: use it and start no container.
    if given_url:
        yield make_url(given_url).set(drivername="postgresql+psycopg")
        return
    ### Start the container; it runs until the end of the session.
    try:
        with _postgres_container() as url:
            yield url
    ### Docker does not answer: explain how to run the tests.
    except DockerException as exc:
        # "from None" keeps the long chain of connection errors out of the report.
        raise pytest.fail.Exception(
            f"The database tests need Docker or {TEST_DATABASE_URL_ENV}. Start Docker, set "
            f'{TEST_DATABASE_URL_ENV}, or leave these tests out: uv run pytest -m "not db". '
            f"Docker error: {exc}",
            pytrace=False,
        ) from None


#### Creates a database with a random name for the duration of a with block.
#### Needs server_url: address of the server with an existing database; its user must be allowed
#### to create databases; template: name of the database to copy, to which nobody may be connected;
#### "template1" of PostgreSQL gives an empty one.
#### Creates the new database and drops it at the end, also after an error; no other database is
#### changed.
#### Yields the address of the new database.
@contextmanager
def _temporary_database(server_url: URL, template: str = "template1") -> Iterator[URL]:
    ## Name of the new database; the random part keeps it apart from every existing one.
    name = f"strata_test_{uuid.uuid4().hex}"
    ## Engine without transactions, because databases cannot be created or dropped inside one.
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name} TEMPLATE {template}"))
    ### Lend the database to the block.
    try:
        yield server_url.set(database=name)
    ### Always drop the database, closing connections that are still open.
    finally:
        with server.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        server.dispose()


#### Runs one Alembic command against a database.
#### Needs url: address of the database; action: alembic.command.upgrade or downgrade;
#### revision: target of the command, e.g. "head".
#### Sets the DB_* variables that migrations/env.py reads only while the command runs.
#### Returns nothing.
def _run_alembic(url: URL, action: Callable[[Config, str], None], revision: str) -> None:
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("DB_HOST", url.host or "")
        environment.setenv("DB_PORT", str(url.port or ""))
        environment.setenv("DB_NAME", url.database or "")
        environment.setenv("DB_USER", url.username or "")
        environment.setenv("DB_PASSWORD", str(url.password or ""))
        action(Config(ALEMBIC_INI), revision)


##### Empty database with the Alembic commands the migration tests run on it.
class MigratedDatabase:
    #### Remembers the database.
    #### Needs url: address of the database; engine: engine connected to it.
    #### Returns nothing.
    def __init__(self, url: URL, engine: Engine) -> None:
        ## Address of the database.
        self._url = url
        ## Engine connected to the database.
        self.engine = engine

    #### Applies all migrations.
    #### Needs nothing more.
    #### Returns nothing.
    def upgrade(self) -> None:
        _run_alembic(self._url, command.upgrade, "head")

    #### Undoes all migrations.
    #### Needs nothing more.
    #### Returns nothing.
    def downgrade(self) -> None:
        _run_alembic(self._url, command.downgrade, "base")


#### Gives a separate database without a schema to a test that runs migrations itself.
#### Needs server_url: the shared server.
#### Creates the database and drops it after the test.
#### Yields the MigratedDatabase.
@pytest.fixture
def empty_database(server_url: URL) -> Iterator[MigratedDatabase]:
    with _temporary_database(server_url) as url:
        ## Engine connected to the new database.
        engine = create_engine(url)
        yield MigratedDatabase(url, engine)
        engine.dispose()


#### Gives the address of a migrated database that the other databases are copied from.
#### Needs server_url: the shared server.
#### Builds the schema once per session with "alembic upgrade head". Tests must not connect to this
#### database, because PostgreSQL copies only a database without connections.
#### Yields the address of the database.
@pytest.fixture(scope="session")
def template_url(server_url: URL) -> Iterator[URL]:
    with _temporary_database(server_url) as url:
        _run_alembic(url, command.upgrade, "head")
        yield url


#### Gives a function that creates databases with the schema and no rows.
#### Needs server_url: the shared server; template_url: the migrated database to copy.
#### Returns a function without parameters, whose with block yields the address of a new database
#### and drops it at the end.
@pytest.fixture(scope="session")
def migrated_database(
    server_url: URL, template_url: URL
) -> Callable[[], AbstractContextManager[URL]]:
    return partial(_temporary_database, server_url, str(template_url.database))


#### Gives a separate database with the schema and no rows to one test.
#### Needs migrated_database: factory of such databases.
#### The test may commit rows and change the database itself; it is dropped after the test.
#### Yields the address of the database with a superuser.
@pytest.fixture
def database_url(migrated_database: Callable[[], AbstractContextManager[URL]]) -> Iterator[URL]:
    with migrated_database() as url:
        yield url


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
