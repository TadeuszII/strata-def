import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import URL, NullPool, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from strata_def_aggregator.judges.weights import WeightsJudge
from strata_def_aggregator.orchestrator import ScanOutcome
from strata_def_aggregator.persistence import load_verdict, save_outcome
from strata_def_contracts import (
    LayerResult,
    Navigation,
    Reason,
    ResultSource,
    SkipReason,
    Status,
)
from strata_def_core.db import LayerResultRow, Scan, VerdictRow
from strata_def_core.ids import new_uuid7

pytestmark = pytest.mark.db

## Moment of the verdict, with microseconds, which the database must keep.
MOMENT = datetime(2026, 12, 1, 12, 0, 0, 123456, tzinfo=UTC)

## Id of the scan used in every test; each test has its own database.
SCAN_ID = new_uuid7()


#### Builds the result of one layer.
#### Needs layer_id: id of the layer; fields: LayerResult fields that differ from a successful
#### result without a score.
#### Returns the LayerResult.
def _result(layer_id: str, **fields: Any) -> LayerResult:
    return LayerResult(
        **(
            {
                "scan_id": SCAN_ID,
                "layer_id": layer_id,
                "layer_version": "0.1.0",
                "source": ResultSource.LAYER,
                "status": Status.OK,
                "started_at": MOMENT,
                "finished_at": MOMENT + timedelta(milliseconds=7),
                "latency_ms": 7,
            }
            | fields
        )
    )


#### Builds the outcome of a scan whose layers ended in every possible way.
#### Needs no parameters.
#### The layer ids are not in alphabetical order, so a lost order would be noticed.
#### Returns the ScanOutcome with the verdict of the weights judge.
def _mixed_outcome() -> ScanOutcome:
    ## Reason with a value of each allowed type.
    reason = Reason(
        code="zeta.sample",
        effect="raises",
        params={"text": "zażółć", "points": 35, "ratio": 0.1, "flag": True, "whole": 2.0},
        text="Sample reason",
    )
    ## Results in layer order.
    results = [
        _result("zeta", score=100 / 3, reasons=[reason], features={"length": 12, "https": True}),
        _result("broken", status=Status.ERROR, error="RuntimeError: boom"),
        _result("slow", status=Status.TIMEOUT, source=ResultSource.AGGREGATOR),
        _result(
            "off",
            status=Status.SKIPPED,
            skip_reason=SkipReason.DISABLED,
            source=ResultSource.AGGREGATOR,
        ),
        _result("alpha", status=Status.SKIPPED, skip_reason=SkipReason.NOT_APPLICABLE),
        _result("beta", score=0.1),
    ]
    return ScanOutcome(
        results=results, verdict=WeightsJudge()(results, lambda: MOMENT), judge_latency_ms=3
    )


#### Runs a check in a session of an async engine, in a fresh event loop.
#### Needs url: address of the database; work: async function that takes the session.
#### Opens one transaction and commits it after the function ends.
#### Returns what the function returned.
def _in_session[T](url: URL, work: Callable[[AsyncSession], Awaitable[T]]) -> T:
    #### Opens the session and runs the function in it.
    #### Needs nothing more.
    #### Returns what the function returned.
    async def run() -> T:
        ## Engine of this event loop; it keeps no connections.
        engine = create_async_engine(url, poolclass=NullPool)
        async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
            return await work(session)

    return asyncio.run(run())


#### Saves an outcome together with the scan it belongs to.
#### Needs url: address of the database; outcome: the outcome.
#### Returns nothing.
def _save(url: URL, outcome: ScanOutcome) -> None:
    #### Adds the scan and then the outcome.
    #### Needs session: open session.
    #### Returns nothing.
    async def work(session: AsyncSession) -> None:
        session.add(
            Scan(
                id=SCAN_ID,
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
                status="queued",
                contract_version="1.0",
                created_at=MOMENT,
            )
        )
        await session.flush()
        await save_outcome(session, outcome)

    _in_session(url, work)


#### Reads the saved row of every layer.
#### Needs url: address of the database.
#### Returns the rows by layer id.
def _result_rows(url: URL) -> dict[str, LayerResultRow]:
    #### Reads all rows.
    #### Needs session: open session.
    #### Returns the rows by layer id.
    async def work(session: AsyncSession) -> dict[str, LayerResultRow]:
        return {row.layer_id: row for row in await session.scalars(select(LayerResultRow))}

    return _in_session(url, work)


#### Checks that a verdict read from the database equals the one of the judge, also in its JSON
#### form, when the layers ended as ok, error, timeout and skipped.
#### Needs database_url: database of the test.
#### Returns nothing.
def test_verdict_with_every_layer_state_is_restored(database_url: URL):
    ## Outcome with its verdict.
    outcome = _mixed_outcome()
    assert outcome.verdict is not None
    _save(database_url, outcome)

    ## Verdict rebuilt from the rows.
    restored = _in_session(database_url, lambda session: load_verdict(session, SCAN_ID))

    assert restored == outcome.verdict
    assert restored.model_dump(mode="json") == outcome.verdict.model_dump(mode="json")


#### Checks that a verdict keeps its final address and redirect chain, and that its moment comes
#### back in UTC when it was given in another time zone.
#### Needs database_url: database of the test.
#### Returns nothing.
def test_navigation_is_restored_and_moment_is_in_utc(database_url: URL):
    ## Outcome whose verdict is completed below.
    outcome = _mixed_outcome()
    assert outcome.verdict is not None
    ## Verdict with navigation, decided at the same moment written in the zone UTC+5.
    verdict = outcome.verdict.model_copy(
        update={
            "navigation": Navigation(
                final_url_redacted="https://example.com/",
                final_registrable_domain="example.com",
                final_on_platform=False,
                final_is_shortener=False,
                chain_redacted=["https://example.org/", "https://example.com/"],
            ),
            "decided_at": MOMENT.astimezone(timezone(timedelta(hours=5))),
        }
    )
    _save(database_url, ScanOutcome(outcome.results, verdict, judge_latency_ms=0))

    ## Verdict rebuilt from the rows.
    restored = _in_session(database_url, lambda session: load_verdict(session, SCAN_ID))

    assert restored == verdict
    assert restored.decided_at.tzinfo is UTC


#### Checks the columns of the verdict row that are not part of the verdict itself.
#### Needs database_url: database of the test.
#### Returns nothing.
def test_verdict_row_has_ordered_scores_and_judge_time(database_url: URL):
    _save(database_url, _mixed_outcome())

    ## The only verdict row.
    row = _in_session(database_url, lambda session: session.scalar(select(VerdictRow)))

    assert row.is_decisive is True
    assert row.latency_ms == 3
    assert (row.judge_input, row.judge_raw_output, row.tokens) == (None, None, None)
    assert row.layer_scores[0] == {
        "layer_id": "zeta",
        "score": 100 / 3,
        "score_calibrated": None,
    }
    assert [scores["layer_id"] for scores in row.layer_scores] == [
        "zeta",
        "broken",
        "slow",
        "off",
        "alpha",
        "beta",
    ]


#### Checks that results are saved without a verdict row when the judge could not decide.
#### Needs database_url: database of the test.
#### Returns nothing.
def test_outcome_without_verdict_saves_only_results(database_url: URL):
    _save(
        database_url,
        ScanOutcome(
            [_result("broken", status=Status.ERROR, error="boom")],
            verdict=None,
            judge_latency_ms=0,
        ),
    )

    assert set(_result_rows(database_url)) == {"broken"}
    assert _in_session(database_url, lambda session: load_verdict(session, SCAN_ID)) is None


#### Checks how the error, the final address and the evidence of a layer are stored.
#### Needs database_url: database of the test.
#### Uses a final address with every part that must be removed and one that cannot be decomposed.
#### Returns nothing.
def test_error_and_final_address_are_converted(database_url: URL):
    ## Full final address.
    final_url = "https://user:secret@example.com/login?token=abc#part"
    ## Results without a verdict, because only the result rows are checked.
    results = [
        _result("broken", status=Status.ERROR, error="RuntimeError: boom"),
        _result("scraper", final_url=final_url, evidence="s3://evidence/1", produced={"a": "b"}),
        _result("blank", final_url="about:blank"),
    ]
    _save(database_url, ScanOutcome(results, verdict=None, judge_latency_ms=0))

    ## Saved rows by layer id.
    rows = _result_rows(database_url)

    assert rows["broken"].error == {"message": "RuntimeError: boom"}
    assert (rows["broken"].final_url_full, rows["broken"].final_url_redacted) == (None, None)
    assert rows["scraper"].error is None
    assert rows["scraper"].final_url_full == final_url
    assert rows["scraper"].final_url_redacted == "https://example.com/login"
    assert rows["scraper"].evidence_key == "s3://evidence/1"
    assert rows["scraper"].produced == {"a": "b"}
    assert rows["blank"].final_url_full == "about:blank"
    assert rows["blank"].final_url_redacted is None
