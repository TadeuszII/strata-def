import os
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from docker.errors import DockerException
from sqlalchemy import URL, Engine, create_engine, make_url, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from strata_def_core.db import (
    Admin,
    AdminAuditLog,
    Base,
    Dataset,
    DatasetItem,
    Feedback,
    GroundTruth,
    LayerResultRow,
    Scan,
    VerdictRow,
)
from strata_def_core.ids import new_uuid7
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.config import testcontainers_config

## Environment variable with the address of a server to use instead of a container.
TEST_DATABASE_URL_ENV = "TEST_DATABASE_URL"

## Alembic settings of the repository.
ALEMBIC_INI = Path(__file__).parents[4] / "migrations" / "alembic.ini"

## Fixed moment used in rows of the tests.
MOMENT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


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


#### Creates an empty database with a random name for the duration of a with block.
#### Needs server_url: address of the server with an existing database; its user must be allowed
#### to create databases.
#### Creates the new database and drops it at the end, also after an error; no other database is
#### changed.
#### Yields the address of the new database.
@contextmanager
def _temporary_database(server_url: URL) -> Iterator[URL]:
    ## Name of the new database; the random part keeps it apart from every existing one.
    name = f"strata_test_{uuid.uuid4().hex}"
    ## Engine without transactions, because databases cannot be created or dropped inside one.
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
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


#### Gives the engine of the database shared by all tests that only read or write rows.
#### Needs server_url: the shared server.
#### Creates the database, builds the schema with "alembic upgrade head" and drops the database
#### after the session.
#### Yields the Engine.
@pytest.fixture(scope="session")
def engine(server_url: URL) -> Iterator[Engine]:
    with _temporary_database(server_url) as url:
        _run_alembic(url, command.upgrade, "head")
        ## Engine connected to the migrated database.
        database_engine = create_engine(url)
        yield database_engine
        database_engine.dispose()


#### Gives a session whose changes disappear after the test.
#### Needs engine: engine of the migrated database.
#### Opens a transaction around the whole test and rolls it back at the end.
#### Yields the Session.
@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with engine.connect() as connection:
        ## Transaction around the whole test.
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as database_session:
            yield database_session
        transaction.rollback()


##### Writer of test rows: fills in valid values for every column a test does not name.
##### A value may be a function of this object, which lets a test table ask for a related row.
class Rows:
    #### Remembers the session.
    #### Needs session: session of the test.
    #### Returns nothing.
    def __init__(self, session: Session) -> None:
        ## Session the rows are written with.
        self._session = session

    #### Writes one row.
    #### Needs model: class of the row; values: columns that differ from the valid defaults, each
    #### a value or a function that takes this object and returns the value.
    #### Creates the required parent rows that are not named, then sends the row to the database
    #### inside a savepoint, so a refused row leaves the transaction usable. A refused row raises
    #### sqlalchemy.exc.IntegrityError.
    #### Returns the written row.
    def add(self, model: type[Base], **values: Any) -> Any:
        ## Values given by the test, with functions replaced by their results.
        given = {name: value(self) if callable(value) else value for name, value in values.items()}
        ## New row with all columns filled in.
        row = model(**(self._defaults(model, given) | given))
        with self._session.begin_nested():
            self._session.add(row)
            self._session.flush()
        return row

    #### Writes one row that the database should refuse.
    #### Needs model and values as in add.
    #### Returns the name of the constraint or unique index that refused the row, or None when the
    #### row was accepted.
    def refused_by(self, model: type[Base], **values: Any) -> str | None:
        ### Try to write the row.
        try:
            self.add(model, **values)
        ### The database refused the row: say which rule did it.
        except IntegrityError as exc:
            return exc.orig.diag.constraint_name
        return None

    #### Prepares valid values for all required columns of a table.
    #### Needs model: class of the row; given: columns set by the test.
    #### Creates a required parent row only when the test does not name one.
    #### Returns the values by column name.
    def _defaults(self, model: type[Base], given: dict[str, Any]) -> dict[str, Any]:
        ## Required parents of each table: column name and class of the parent row.
        parents = {
            LayerResultRow: {"scan_id": Scan},
            VerdictRow: {"scan_id": Scan},
            Feedback: {"scan_id": Scan},
            AdminAuditLog: {"admin_id": Admin},
            DatasetItem: {"dataset_id": Dataset, "ground_truth_id": GroundTruth},
        }
        ## Ids of newly created parents for the columns the test does not name.
        parent_ids = {
            column: self.add(parent).id
            for column, parent in parents.get(model, {}).items()
            if column not in given
        }
        return self._plain_defaults(model) | parent_ids

    #### Lists valid values for the required columns that do not point to other rows.
    #### Needs model: class of the row.
    #### Gives unique columns a new random value on every call.
    #### Returns the values by column name.
    def _plain_defaults(self, model: type[Base]) -> dict[str, Any]:
        ## Text that differs on every call.
        unique = uuid.uuid4().hex
        ### Choose the values of the given table.
        match model.__tablename__:
            ### A waiting top scan of a live page.
            case "scans":
                return {
                    "id": new_uuid7(),
                    "depth": 0,
                    "origin": "api",
                    "mode": "live",
                    "url_full": "https://example.com/login?user=1",
                    "url_redacted": "https://example.com/login",
                    "scheme": "https",
                    "host_ascii": "example.com",
                    "host_unicode": "example.com",
                    "registrable_domain": "example.com",
                    "suffix": "com",
                    "status": "queued",
                    "contract_version": "1.0",
                    "created_at": MOMENT,
                }
            ### A successful result with a score.
            case "layer_results":
                return {
                    "contract_version": "1.0",
                    "layer_id": "url_lexical",
                    "layer_version": "1.0.0",
                    "artifact_versions": {},
                    "source": "layer",
                    "status": "ok",
                    "reasons": [],
                    "features": {},
                    "late": False,
                    "partial": False,
                    "started_at": MOMENT,
                    "finished_at": MOMENT,
                    "latency_ms": 0,
                }
            ### A decisive verdict of a judge.
            case "verdicts":
                return {
                    "contract_version": "1.0",
                    "source": "layers",
                    "judge_id": "weights",
                    "judge_version": "1.0.0",
                    "input_mode": "T1",
                    "is_decisive": True,
                    "verdict": "WARN",
                    "risk": 57.5,
                    "layer_scores": {},
                    "missing_layers": [],
                    "decided_at": MOMENT,
                }
            ### A snapshot made by the Scraper.
            case "snapshots":
                return {
                    "source": "scraper",
                    "final_url_full": "https://example.com/login?user=1",
                    "final_url_redacted": "https://example.com/login",
                    "navigation_chain": [],
                    "load_interrupted": False,
                }
            ### A report that was not reviewed yet.
            case "feedback":
                return {
                    "reported_label": "legit",
                    "review_status": "new",
                    "created_at": MOMENT,
                }
            ### An active account; the hash is not a real one.
            case "admins":
                return {
                    "login": unique,
                    "password_hash": "not-a-real-hash",
                    "active": True,
                    "created_at": MOMENT,
                }
            ### A change of some setting.
            case "admin_audit_log":
                return {"action": "update", "target": "layer_settings", "created_at": MOMENT}
            ### A labelled address.
            case "ground_truth":
                return {
                    "granularity": "url",
                    "url": f"https://example.com/{unique}?user=1",
                    "url_redacted": f"https://example.com/{unique}",
                    "registrable_domain": "example.com",
                    "label": "phishing",
                    "label_source": "source_a",
                    "first_seen": MOMENT,
                    "last_seen": MOMENT,
                    "conflict": False,
                }
            ### A data set with a unique name.
            case "datasets":
                return {"name": unique, "version": "1", "split_rules": {}}
            ### An entry used for training.
            case "dataset_items":
                return {"split": "train"}
            ### A running experiment.
            case "experiments":
                return {
                    "name": "baseline",
                    "config": {},
                    "git_commit": "0000000",
                    "started_at": MOMENT,
                }
            ### An active calibration map.
            case "calibration_maps":
                return {
                    "layer_id": "url_lexical",
                    "layer_version": "1.0.0",
                    "artifact_versions": {},
                    "method": "platt",
                    "params": {},
                    "active": True,
                    "created_at": MOMENT,
                }
            ### Settings of an enabled layer.
            case "layer_settings":
                return {"layer_id": unique, "enabled": True, "config": {}, "updated_at": MOMENT}
            ### Some system setting.
            case "system_settings":
                return {"key": unique, "value": 1, "updated_at": MOMENT}
            ### A table without defaults: the test cannot go on.
            case name:
                raise ValueError(f"no default values for table {name!r}")


#### Gives the writer of test rows.
#### Needs session: session of the test.
#### Returns the Rows.
@pytest.fixture
def rows(session: Session) -> Rows:
    return Rows(session)


#### Gives the class that writes test rows, for a test that opens its own session.
#### Needs no parameters.
#### Returns the class Rows.
@pytest.fixture
def rows_class() -> type[Rows]:
    return Rows
