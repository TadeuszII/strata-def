import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import URL, Engine, create_engine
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

## Fixed moment used in rows of the tests.
MOMENT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


#### Gives the engine of the database shared by all tests that only read or write rows.
#### Needs migrated_database: factory of databases with the schema.
#### Creates the database and drops it after the session.
#### Yields the Engine.
@pytest.fixture(scope="session")
def engine(migrated_database: Callable[[], AbstractContextManager[URL]]) -> Iterator[Engine]:
    with migrated_database() as url:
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
