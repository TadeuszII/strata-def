import logging
import os
import secrets
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import URL, Engine, create_engine, func, select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from strata_def_aggregator.judges.weights import WeightsJudge
from strata_def_contracts import LayerInput, LayerResult
from strata_def_core.db import LayerResultRow, Scan, VerdictRow
from strata_def_core.ids import new_uuid7

pytestmark = pytest.mark.db

## Address with userinfo and parameters.
URL_WITH_PARAMETERS = "https://user@login.example.com/a/b?token=abc&x=1#part"

## Answer given while the database does not work.
UNAVAILABLE = {"detail": "The service is temporarily unavailable. Try again later."}


#### Starts a scan and returns its id.
#### Needs client: test client of the application; url: address to scan.
#### Returns the scan id as text.
def _start(client: Any, url: str = "https://example.com/") -> str:
    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": url})
    assert response.status_code == 202, response.text
    return response.json()["scan_id"]


#### Waits for the end of a scan.
#### Needs client: test client of the application; scan_id: id of the scan.
#### Returns the answer of GET /scan/{id}?wait=true.
def _wait(client: Any, scan_id: str) -> Any:
    return client.get(f"/scan/{scan_id}", params={"wait": "true"})


#### Reads all rows of a table.
#### Needs database: engine of the database; model: class of the table.
#### Returns the rows, readable after the session is closed.
def _rows(database: Engine, model: type) -> list[Any]:
    with Session(database) as session:
        return list(session.scalars(select(model)))


#### Runs SQL commands in one committed transaction.
#### Needs database: engine of the database; statements: the commands.
#### Returns nothing.
def _execute(database: Engine, *statements: str) -> None:
    with database.begin() as connection:
        ### Run each command.
        for statement in statements:
            connection.execute(text(statement))


#### Writes a scan as an earlier run of the API would leave it.
#### Needs database: engine of the database; status: status of the scan; final_at: its end, None
#### for a queued one.
#### Returns the id of the scan.
def _insert_scan(database: Engine, status: str, final_at: datetime | None) -> Any:
    ## Id of the scan.
    scan_id = new_uuid7()
    with Session(database) as session, session.begin():
        session.add(
            Scan(
                id=scan_id,
                depth=0,
                origin="api",
                mode="live",
                url_full="https://example.com/",
                url_redacted="https://example.com/",
                scheme="https",
                host_ascii="example.com",
                host_unicode="example.com",
                registrable_domain="example.com",
                suffix="com",
                status=status,
                contract_version="1.0",
                created_at=datetime(2026, 12, 1, tzinfo=UTC),
                final_at=final_at,
            )
        )
    return scan_id


#### Checks everything one finished scan leaves in the database.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Uses a judge that takes 20 ms, so its time cannot be 0.
#### Returns nothing.
def test_finished_scan_is_saved_with_results_and_verdict(fake_layer, make_client, database: Engine):
    #### Decides like the weights judge after 20 ms.
    #### Needs results: layer results; clock: the scan clock.
    #### Returns the Verdict.
    def slow_judge(results: list[LayerResult], clock: Any) -> Any:
        time.sleep(0.02)
        return WeightsJudge()(results, clock)

    ## Client of an application with two layers.
    client = make_client([fake_layer("first", 10.0), fake_layer("second", 30.0)], judge=slow_judge)

    ## Id of the scan.
    scan_id = _start(client, URL_WITH_PARAMETERS)
    assert _wait(client, scan_id).json()["status"] == "final"

    (scan,) = _rows(database, Scan)
    assert str(scan.id) == scan_id
    assert (scan.origin, scan.mode, scan.depth, scan.status) == ("api", "live", 0, "final")
    assert scan.url_full == URL_WITH_PARAMETERS
    assert scan.url_redacted == "https://login.example.com/a/b"
    assert (scan.scheme, scan.suffix) == ("https", "com")
    assert scan.host_ascii == scan.host_unicode == "login.example.com"
    assert scan.registrable_domain == "example.com"
    assert scan.contract_version == "1.0"
    assert scan.final_at >= scan.created_at
    assert {(row.layer_id, row.score) for row in _rows(database, LayerResultRow)} == {
        ("first", 10.0),
        ("second", 30.0),
    }
    (verdict,) = _rows(database, VerdictRow)
    assert (verdict.is_decisive, verdict.verdict, verdict.risk) == (True, "ALLOW", 20.0)
    assert verdict.latency_ms >= 20


#### Checks that a restart of the application does not change the answer.
#### Needs fake_layer and make_client fixtures.
#### One layer succeeds and one fails; the second application uses the same database.
#### Returns nothing.
def test_answer_is_identical_after_restart(fake_layer, make_client):
    ## Layers of both applications.
    layers = [fake_layer("zeta", 100 / 3), fake_layer("alpha", error=RuntimeError("boom"))]
    ## Application before the restart.
    client = make_client(layers)
    ## Id of the scan.
    scan_id = _start(client)
    ## Answer before the restart.
    before = _wait(client, scan_id)
    assert before.json()["status"] == "final"
    client.__exit__(None, None, None)

    ## Answer of a new application.
    after = make_client(layers).get(f"/scan/{scan_id}")

    assert after.content == before.content


#### Checks that a scan without any usable result keeps the results of its layers.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Returns nothing.
def test_scan_without_usable_result_saves_results(fake_layer, make_client, database: Engine):
    ## Client of an application whose only layer fails.
    client = make_client([fake_layer(error=RuntimeError("boom"))])

    assert _wait(client, _start(client)).json()["status"] == "failed"

    assert [scan.status for scan in _rows(database, Scan)] == ["failed"]
    assert [row.error for row in _rows(database, LayerResultRow)] == [
        {"message": "RuntimeError: boom"}
    ]
    assert _rows(database, VerdictRow) == []


#### Checks that an exception of the judge leaves a failed scan without results, and its id in
#### the log.
#### Needs fake_layer, make_client and caplog fixtures; database: engine of the database.
#### Returns nothing.
def test_judge_exception_saves_only_the_status(fake_layer, make_client, database: Engine, caplog):
    #### Judge that always fails.
    #### Needs results and clock (unused).
    #### Raises RuntimeError.
    def broken_judge(results: list[LayerResult], clock: Any) -> Any:
        raise RuntimeError("judge broken")

    ## Client of an application with the broken judge.
    client = make_client([fake_layer()], judge=broken_judge)
    ## Id of the scan.
    scan_id = _start(client)

    assert _wait(client, scan_id).json()["status"] == "failed"

    (scan,) = _rows(database, Scan)
    assert scan.status == "failed"
    assert scan.final_at is not None
    assert _rows(database, LayerResultRow) == _rows(database, VerdictRow) == []
    assert f"scan {scan_id} failed" in caplog.text


#### Checks that the start ends interrupted scans, logs their number and leaves ended ones alone.
#### Needs fake_layer, make_client and caplog fixtures; database: engine of the database.
#### Returns nothing.
def test_start_fails_interrupted_scans(fake_layer, make_client, database: Engine, caplog):
    ## Moment the ended scans ended.
    ended = datetime(2026, 12, 2, tzinfo=UTC)
    ## Ids of the interrupted scan and of two ended ones.
    queued = _insert_scan(database, "queued", None)
    final = _insert_scan(database, "final", ended)
    failed = _insert_scan(database, "failed", ended)
    ## Moment before the start.
    before = datetime.now(UTC)

    with caplog.at_level(logging.INFO, logger="strata_def_api"):
        ## Client of the started application.
        client = make_client([fake_layer()])

    ## Rows of all scans by id.
    scans = {scan.id: scan for scan in _rows(database, Scan)}
    assert scans[queued].status == "failed"
    assert before <= scans[queued].final_at <= datetime.now(UTC)
    assert (scans[final].status, scans[final].final_at) == ("final", ended)
    assert (scans[failed].status, scans[failed].final_at) == ("failed", ended)
    assert client.get(f"/scan/{queued}").json()["status"] == "failed"
    assert "Interrupted scans marked as failed: 1" in caplog.text


#### Checks that a queued scan that does not run in this process is reported as failed.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Writes the scan after the start, so the start does not change it.
#### Returns nothing.
def test_queued_scan_that_does_not_run_is_reported_failed(
    fake_layer, make_client, database: Engine
):
    ## Client of the started application.
    client = make_client([fake_layer()])
    ## Id of a scan nobody runs.
    scan_id = _insert_scan(database, "queued", None)

    assert client.get(f"/scan/{scan_id}").json() == {
        "scan_id": str(scan_id),
        "status": "failed",
        "verdict": None,
    }


#### Checks that the application does not start without the tables.
#### Needs fake_layer and make_client fixtures; server_url: default database of the server, which
#### has no tables of the system.
#### Returns nothing.
def test_application_does_not_start_without_tables(fake_layer, make_client, server_url: URL):
    with pytest.raises(ProgrammingError, match="scans"):
        make_client([fake_layer()], url=server_url)


#### Checks that the application does not start when the database does not exist.
#### Needs fake_layer and make_client fixtures; server_url: the shared server.
#### Returns nothing.
def test_application_does_not_start_without_database(fake_layer, make_client, server_url: URL):
    with pytest.raises(OperationalError):
        make_client([fake_layer()], url=server_url.set(database="strata_test_missing"))


#### Checks the answers after the database disappears under a running application.
#### Needs fake_layer, make_client and caplog fixtures; database: engine of the database;
#### server_url: the shared server.
#### Drops the database together with the open connections of the application.
#### Returns nothing.
def test_lost_database_gives_503(
    fake_layer, make_client, database: Engine, server_url: URL, caplog
):
    ## Inputs received by the layer.
    calls: list[LayerInput] = []
    ## Client of the started application.
    client = make_client([fake_layer(calls=calls)])
    ## Id of a finished scan.
    scan_id = _start(client)
    assert _wait(client, scan_id).json()["status"] == "final"
    ## Engine connected to another database of the server.
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"DROP DATABASE {database.url.database} WITH (FORCE)"))
        ## Answers of the endpoints that need the database.
        answers = [
            client.post("/scan", json={"url": URL_WITH_PARAMETERS}),
            client.get(f"/scan/{scan_id}"),
            _wait(client, scan_id),
        ]
        ## Answer of the endpoint that does not.
        health = client.get("/health")
        # The fixture drops the database at the end, so it must exist again.
        connection.execute(text(f"CREATE DATABASE {database.url.database}"))
    server.dispose()

    assert [(answer.status_code, answer.json()) for answer in answers] == [(503, UNAVAILABLE)] * 3
    assert (health.status_code, health.json()) == (200, {"status": "ok"})
    assert len(calls) == 1
    assert len(client.app.state.running_scans) == 0
    assert f"scan {scan_id} was not read" in caplog.text
    assert "token=abc" not in caplog.text


#### Checks that closed connections do not disturb the application once the database answers.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Ends every connection of the application on the server, as a restart of the database does.
#### Returns nothing.
def test_application_recovers_from_closed_connections(fake_layer, make_client, database: Engine):
    ## Client of the started application.
    client = make_client([fake_layer()])
    _wait(client, _start(client))
    _execute(
        database,
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = current_database() AND pid <> pg_backend_pid()",
    )

    assert _wait(client, _start(client)).json()["status"] == "final"


#### Checks that a failed save leaves no partial data and still wakes up the waiting client.
#### Needs fake_layer, make_client and caplog fixtures; database: engine of the database.
#### A trigger refuses every verdict, after the results of the layers were sent. The waiting
#### limit is 60 s, so a client that is not woken up would exceed the time checked here.
#### Returns nothing.
def test_failed_save_leaves_no_partial_data(fake_layer, make_client, database: Engine, caplog):
    _execute(
        database,
        "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'refused'; END $$",
        "CREATE TRIGGER refuse BEFORE INSERT ON verdicts FOR EACH ROW EXECUTE FUNCTION refuse()",
    )
    ## Client whose layer works long enough for the request below to wait.
    client = make_client([fake_layer(delay=0.3)])
    ## Id of the scan.
    scan_id = _start(client)
    ## Moment before waiting, in monotonic seconds.
    start = time.monotonic()

    ## Answer after waiting.
    answer = _wait(client, scan_id)

    assert answer.json() == {"scan_id": scan_id, "status": "failed", "verdict": None}
    assert time.monotonic() - start < 5
    assert _rows(database, LayerResultRow) == _rows(database, VerdictRow) == []
    assert [scan.status for scan in _rows(database, Scan)] == ["failed"]
    assert f"results of scan {scan_id} were not saved" in caplog.text


#### Checks that the client is woken up also when the scan cannot even be marked as failed.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### A trigger refuses every change of a scan, so the row stays queued.
#### Returns nothing.
def test_scan_that_cannot_be_marked_is_reported_failed(fake_layer, make_client, database: Engine):
    ## Client whose layer works long enough for the request below to wait.
    client = make_client([fake_layer(delay=0.3)])
    _execute(
        database,
        "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'refused'; END $$",
        "CREATE TRIGGER refuse BEFORE UPDATE ON scans FOR EACH ROW EXECUTE FUNCTION refuse()",
    )

    assert _wait(client, _start(client)).json()["status"] == "failed"

    assert [scan.status for scan in _rows(database, Scan)] == ["queued"]
    assert _rows(database, LayerResultRow) == []


#### Checks that a client waiting for a scan holds no database connection.
#### Needs fake_layer and make_client fixtures.
#### Waits in a second thread for a scan of one second, and looks at the pool after
#### the waiting request has surely reached the application.
#### Returns nothing.
def test_waiting_client_holds_no_connection(fake_layer, make_client):
    ## Client whose layer works for a second.
    client = make_client([fake_layer(delay=1.0)])
    ## Connection pool of the application.
    pool = client.app.state.sessions.kw["bind"].pool
    ## Id of the scan.
    scan_id = _start(client)
    ## Set when the waiting request starts to wait.
    waiting = threading.Event()
    ## Running scans of the application.
    running_scans = client.app.state.running_scans
    ## Original method, called by the recording one.
    wait_finished = running_scans.wait_finished

    #### Reports that a request waits, then waits as usual.
    #### Needs the parameters of RunningScans.wait_finished.
    #### Returns nothing.
    async def recorded(*args: Any) -> None:
        waiting.set()
        await wait_finished(*args)

    running_scans.wait_finished = recorded
    with ThreadPoolExecutor(1) as executor:
        ## Waiting request.
        answer = executor.submit(_wait, client, scan_id)
        assert waiting.wait(timeout=5)

        ## Connections in use at several moments of the wait.
        in_use = []
        ### Look at the pool a few times.
        for _ in range(5):
            time.sleep(0.05)
            in_use.append(pool.checkedout())

        assert not answer.done()
        assert in_use == [0] * 5
        assert answer.result().json()["status"] == "final"


#### Checks that 50 scans sent at once all end and leave nothing in memory.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Returns nothing.
def test_50_scans_at_once_end_as_final(fake_layer, make_client, database: Engine):
    ## Client of an application with one fast layer.
    client = make_client([fake_layer(delay=0.05)])

    with ThreadPoolExecutor(50) as executor:
        ## Ids of the scans.
        scan_ids = list(executor.map(lambda _: _start(client), range(50)))
        ## Statuses after waiting.
        statuses = list(executor.map(lambda i: _wait(client, i).json()["status"], scan_ids))

    assert statuses == ["final"] * 50
    assert len(client.app.state.running_scans) == 0
    with Session(database) as session:
        ### Each scan has one result and one verdict.
        for model in (Scan, LayerResultRow, VerdictRow):
            assert session.scalar(select(func.count()).select_from(model)) == 50


#### Checks the whole flow with the privileges of strata_api.
#### Needs free_api_role: guard of the role, which must come first; request: access to
#### empty_database, created only after the guard; fake_layer and make_client fixtures.
#### The migrate command prepares the database in a separate process, as in docker-compose.
#### Returns nothing.
def test_flow_works_as_strata_api(
    free_api_role: None, request: pytest.FixtureRequest, fake_layer, make_client
):
    ## Address of the empty database with its owner.
    owner_url: URL = request.getfixturevalue("empty_database").engine.url
    ## Password of the API.
    password = secrets.token_hex(16)
    subprocess.run(
        [sys.executable, "-m", "strata_def_core.db.migrate"],
        env=os.environ
        | {
            "DB_HOST": owner_url.host or "",
            "DB_PORT": str(owner_url.port or ""),
            "DB_NAME": owner_url.database or "",
            "DB_USER": owner_url.username or "",
            "DB_PASSWORD": str(owner_url.password or ""),
            "DB_API_PASSWORD": password,
        },
        check=True,
        capture_output=True,
    )
    ## Client of an application connected as the API user.
    client = make_client(
        [fake_layer()], url=owner_url.set(username="strata_api", password=password)
    )

    ## Id of the scan.
    scan_id = _start(client)

    assert _wait(client, scan_id).json()["status"] == "final"
    assert client.get(f"/scan/{scan_id}").json()["verdict"]["risk"] == 10.0
    client.__exit__(None, None, None)


#### Checks that an address PostgreSQL cannot store is refused before anything is saved.
#### Needs escape: JSON escape of the character (parametrized); fake_layer and make_client
#### fixtures; database: engine of the database.
#### Sends the body as raw text, because a JSON library could refuse the unpaired surrogate.
#### Returns nothing.
@pytest.mark.parametrize("escape", [r"\u0000", r"\ud800", r"\udfff"])
def test_address_that_cannot_be_stored_is_rejected(
    escape: str, fake_layer, make_client, database: Engine
):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of POST /scan.
    response = client.post(
        "/scan",
        content='{"url": "https://example.com/' + escape + '"}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "The address is not a valid http or https address."}
    assert _rows(database, Scan) == []
    assert len(client.app.state.running_scans) == 0


#### Checks that a character written as a surrogate pair is an ordinary address.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Returns nothing.
def test_address_with_surrogate_pair_is_accepted(fake_layer, make_client, database: Engine):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of POST /scan.
    response = client.post(
        "/scan",
        content=r'{"url": "https://example.com/\ud83d\ude00"}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 202
    assert [scan.url_full for scan in _rows(database, Scan)] == ["https://example.com/😀"]


#### Checks that the time zone of the server does not change the answer.
#### Needs fake_layer and make_client fixtures; database: engine of the database.
#### Changes the zone between two reads of the same scan; only a new application gets it, because
#### open connections keep their zone.
#### Returns nothing.
def test_server_time_zone_does_not_change_the_answer(fake_layer, make_client, database: Engine):
    ## Application that runs the scan.
    client = make_client([fake_layer()])
    ## Id of the scan.
    scan_id = _start(client)
    ## Answer with the original zone.
    before = _wait(client, scan_id)
    _execute(database, f"ALTER DATABASE {database.url.database} SET timezone = 'Asia/Tokyo'")
    with database.connect() as connection:
        assert connection.execute(text("SHOW timezone")).scalar_one() == "Asia/Tokyo"

    ## Answer with the changed zone.
    after = make_client([fake_layer()]).get(f"/scan/{scan_id}")

    assert before.json()["verdict"]["decided_at"].endswith("Z")
    assert after.content == before.content
