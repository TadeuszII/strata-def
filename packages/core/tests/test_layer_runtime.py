import asyncio
import math
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from strata_def_contracts import (
    Effect,
    LayerInput,
    LayerManifest,
    LayerResult,
    Mode,
    Origin,
    Reason,
    ResultSource,
    Role,
    SkipReason,
    Status,
    Target,
)
from strata_def_core.layer_runtime import Assess, Clock, LayerOutcome, run_layer

## Real UUID version 7 used as the id of the scan in tests.
SCAN_ID = "019a5e2b-6c00-7a3e-8f21-4b5c6d7e8f90"

## Moment the example scan was created.
CREATED_AT = datetime(2026, 11, 7, 14, 40, 0, tzinfo=UTC)

## Moment by which every layer of the example scan must finish (50 seconds after creation).
DEADLINE_AT = CREATED_AT + timedelta(seconds=50)

## Moment the layer starts in tests, 10 ms after the scan was created.
STARTED_AT = CREATED_AT + timedelta(milliseconds=10)

## Moment the layer finishes in tests, 1.5 seconds after it started.
FINISHED_AT = STARTED_AT + timedelta(milliseconds=1500)


#### Builds a manifest of a test layer.
#### Needs role: assessor or collector, assessor by default.
#### Fills a part I layer "url_test" version 1.2.3 with one reason code "url_test.hit".
#### Returns the LayerManifest.
def _manifest(role: Role = Role.ASSESSOR) -> LayerManifest:
    return LayerManifest(
        id="url_test",
        name="Test layer",
        latin="Stratum probationis",
        part="I",
        role=role,
        version="1.2.3",
        needs=[],
        description="Layer used in runtime tests.",
        reason_codes=["url_test.hit"],
    )


#### Builds the decomposed form of https://paypa1.co.uk/login?session=abc.
#### Needs no parameters.
#### Writes the fields with the values parse_url gives for this address.
#### Returns the Target.
def _target() -> Target:
    return Target(
        url="https://paypa1.co.uk/login?session=abc",
        url_redacted="https://paypa1.co.uk/login",
        scheme="https",
        has_userinfo=False,
        userinfo="",
        has_backslash=False,
        host_unicode="paypa1.co.uk",
        host_ascii="paypa1.co.uk",
        subdomain="",
        registrable_domain="paypa1.co.uk",
        suffix="co.uk",
        port=None,
        path="/login",
        is_ip=False,
        ip_obfuscated=False,
        is_idn=False,
        on_platform=False,
    )


#### Builds the input of a live top-level test scan.
#### Needs disabled_layers: ids of layers disabled for the scan, none by default.
#### Uses SCAN_ID, CREATED_AT, DEADLINE_AT and the example target.
#### Returns the LayerInput.
def _layer_input(disabled_layers: list[str] | None = None) -> LayerInput:
    return LayerInput(
        scan_id=SCAN_ID,
        mode=Mode.LIVE,
        origin=Origin.EXTENSION_CLICK,
        created_at=CREATED_AT,
        deadline_at=DEADLINE_AT,
        disabled_layers=disabled_layers or [],
        target=_target(),
    )


#### Builds a fake clock that returns the given moments one by one.
#### Needs moments: aware datetimes in the order the clock is read.
#### Wraps the moments in an iterator; reading the clock more times than there are moments
#### raises an error (StopIteration, seen as RuntimeError inside a coroutine), so an
#### unexpected clock reading fails the test.
#### Returns the clock function.
def _fake_clock(*moments: datetime) -> Clock:
    ## Iterator over the moments still to be returned.
    remaining: Iterator[datetime] = iter(moments)
    return remaining.__next__


#### Builds an assessment function that always returns the same outcome and records calls.
#### Needs outcome: the outcome to return; calls: list to which each received input is added,
#### or None to record nothing.
#### Defines an async function that appends its input to calls and returns outcome.
#### Returns the assessment function.
def _returning(outcome: LayerOutcome, calls: list[LayerInput] | None = None) -> Assess:
    #### Returns the fixed outcome.
    #### Needs layer_input: input of the scan.
    #### Appends the input to calls when a list was given.
    #### Returns the fixed outcome.
    async def assess(layer_input: LayerInput) -> LayerOutcome:
        ### A call list was given: record the input.
        if calls is not None:
            calls.append(layer_input)
        return outcome

    return assess


#### Runs run_layer to completion in a fresh event loop.
#### Needs manifest: the layer's manifest; assess: the assessment function; layer_input:
#### input of the scan; clock: the fake clock.
#### Calls asyncio.run on the run_layer coroutine.
#### Returns what run_layer returned.
def _run(
    manifest: LayerManifest, assess: Assess, layer_input: LayerInput, clock: Clock
) -> LayerResult | None:
    return asyncio.run(run_layer(manifest, assess, layer_input, clock))


#### Checks that a layer disabled for the scan returns None without assessing.
#### Needs no parameters.
#### Disables the test layer in the input and records assessment calls.
#### Returns nothing.
def test_run_layer_returns_none_when_layer_disabled():
    ## Inputs the assessment received.
    calls: list[LayerInput] = []

    ## Value returned by run_layer.
    result = _run(
        _manifest(),
        _returning(LayerOutcome(score=10.0), calls),
        _layer_input(disabled_layers=["url_test"]),
        _fake_clock(),
    )

    assert result is None
    assert calls == []


#### Checks that a layer started at or after the deadline reports deadline_passed.
#### Needs now: the moment the clock shows at the start, at or after the deadline.
#### Runs the layer with that clock and records assessment calls.
#### Returns nothing.
@pytest.mark.parametrize("now", [DEADLINE_AT, DEADLINE_AT + timedelta(seconds=1)])
def test_run_layer_skips_when_deadline_passed(now: datetime):
    ## Inputs the assessment received.
    calls: list[LayerInput] = []

    ## Result of the late layer.
    result = _run(
        _manifest(), _returning(LayerOutcome(score=10.0), calls), _layer_input(), _fake_clock(now)
    )

    assert result is not None
    assert result.status is Status.SKIPPED
    assert result.skip_reason is SkipReason.DEADLINE_PASSED
    assert result.source is ResultSource.LAYER
    assert result.score is None
    assert result.started_at == result.finished_at == now
    assert result.latency_ms == 0
    assert calls == []


#### Checks that the start and finish moments come from the clock around the assessment.
#### Needs no parameters.
#### Runs a successful layer with a clock returning STARTED_AT and FINISHED_AT.
#### Returns nothing.
def test_run_layer_records_start_and_finish_from_clock():
    ## Result of the layer.
    result = _run(
        _manifest(),
        _returning(LayerOutcome(score=10.0)),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.started_at == STARTED_AT
    assert result.finished_at == FINISHED_AT


#### Checks that latency_ms is the clock difference in whole milliseconds, rounded down.
#### Needs no parameters.
#### Runs a layer whose clock advances by 1234.9 ms.
#### Returns nothing.
def test_run_layer_computes_latency_from_clock():
    ## Result of the layer.
    result = _run(
        _manifest(),
        _returning(LayerOutcome(score=10.0)),
        _layer_input(),
        _fake_clock(STARTED_AT, STARTED_AT + timedelta(microseconds=1_234_900)),
    )

    assert result is not None
    assert result.latency_ms == 1234


#### Checks that an exception in the assessment becomes an error result.
#### Needs no parameters.
#### Runs an assessment that raises RuntimeError and inspects the result.
#### Returns nothing.
def test_run_layer_turns_exception_into_error_result():
    #### Fails the way a broken layer would.
    #### Needs layer_input: input of the scan (unused).
    #### Raises RuntimeError at once.
    #### Returns nothing.
    async def failing(layer_input: LayerInput) -> LayerOutcome:
        ### Always: simulate a failure inside the layer.
        raise RuntimeError("resolver unreachable")

    ## Result of the failed layer.
    result = _run(_manifest(), failing, _layer_input(), _fake_clock(STARTED_AT, FINISHED_AT))

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.error == "RuntimeError: resolver unreachable"
    assert result.finished_at == FINISHED_AT


#### Checks that cancelling the assessment is not turned into an error result.
#### Needs no parameters.
#### Runs an assessment that raises asyncio.CancelledError and expects it from run_layer.
#### Returns nothing.
def test_run_layer_propagates_cancelled_error():
    #### Behaves like a layer task cancelled by the orchestrator.
    #### Needs layer_input: input of the scan (unused).
    #### Raises asyncio.CancelledError at once.
    #### Returns nothing.
    async def cancelled(layer_input: LayerInput) -> LayerOutcome:
        ### Always: simulate cancellation at the deadline.
        raise asyncio.CancelledError

    ### run_layer must let the cancellation through.
    with pytest.raises(asyncio.CancelledError):
        _run(_manifest(), cancelled, _layer_input(), _fake_clock(STARTED_AT, FINISHED_AT))


#### Checks that a not-applicable outcome becomes a skipped result with reasons and features.
#### Needs no parameters.
#### Runs a layer whose outcome is not applicable but still carries a score, a reason and a
#### feature.
#### Returns nothing.
def test_run_layer_reports_not_applicable():
    ## Reason explaining why the layer does not apply.
    reason = Reason(code="url_test.hit", effect=Effect.LOWERS, text="Page is on a platform")

    ## Result of the layer.
    result = _run(
        _manifest(),
        _returning(
            LayerOutcome(
                score=40.0, reasons=[reason], features={"on_platform": True}, not_applicable=True
            )
        ),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.status is Status.SKIPPED
    assert result.skip_reason is SkipReason.NOT_APPLICABLE
    assert result.source is ResultSource.LAYER
    assert result.score is None
    assert result.reasons == [reason]
    assert result.features == {"on_platform": True}


#### Checks that a regular outcome becomes an ok result with every outcome field and the
#### shared identity fields.
#### Needs no parameters.
#### Runs a layer with a fully filled outcome and records the input it received.
#### Returns nothing.
def test_run_layer_returns_ok_result_from_outcome():
    ## Reason raising the risk.
    reason = Reason(
        code="url_test.hit", effect=Effect.RAISES, params={"n": 1}, text="Test rule matched"
    )
    ## Inputs the assessment received.
    calls: list[LayerInput] = []
    ## Input of the scan.
    layer_input = _layer_input()

    ## Result of the layer.
    result = _run(
        _manifest(),
        _returning(
            LayerOutcome(
                score=72.5,
                reasons=[reason],
                features={"hits": 1},
                partial=True,
                artifact_versions={"rules": "r1"},
                evidence="s3://evidence/1",
            ),
            calls,
        ),
        layer_input,
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert calls == [layer_input]
    assert result is not None
    assert result.status is Status.OK
    assert result.skip_reason is None
    assert result.score == 72.5
    assert result.reasons == [reason]
    assert result.features == {"hits": 1}
    assert result.partial is True
    assert result.artifact_versions == {"rules": "r1"}
    assert result.evidence == "s3://evidence/1"
    assert result.error is None
    assert str(result.scan_id) == SCAN_ID
    assert result.layer_id == "url_test"
    assert result.layer_version == "1.2.3"
    assert result.source is ResultSource.LAYER
    assert result.late is False


#### Checks that a collector layer may finish ok without a score and pass on its data.
#### Needs no parameters.
#### Runs a collector whose outcome has final_url and produced and no score.
#### Returns nothing.
def test_run_layer_accepts_collector_ok_without_score():
    ## Result of the collector.
    result = _run(
        _manifest(Role.COLLECTOR),
        _returning(
            LayerOutcome(
                score=None,
                final_url="https://paypa1.co.uk/login?session=abc",
                produced={"snapshot_id": "snap-001"},
            )
        ),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.status is Status.OK
    assert result.score is None
    assert result.final_url == "https://paypa1.co.uk/login?session=abc"
    assert result.produced == {"snapshot_id": "snap-001"}


#### Checks that an assessor finishing ok without a score becomes an error result.
#### Needs no parameters.
#### Runs an assessor whose outcome has score None.
#### Returns nothing.
def test_run_layer_rejects_assessor_ok_without_score():
    ## Result of the assessor.
    result = _run(
        _manifest(Role.ASSESSOR),
        _returning(LayerOutcome(score=None)),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.error is not None
    assert "assessor" in result.error


#### Checks that a collector returning a score becomes an error result.
#### Needs no parameters.
#### Runs a collector whose outcome has a score.
#### Returns nothing.
def test_run_layer_rejects_collector_with_score():
    ## Result of the collector.
    result = _run(
        _manifest(Role.COLLECTOR),
        _returning(LayerOutcome(score=10.0)),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.error is not None
    assert "collector" in result.error


#### Checks that a reason with another layer's prefix becomes an error result.
#### Needs no parameters.
#### Runs a layer whose outcome carries a reason coded for url_brand; the contract rejects
#### the result and run_layer must not raise.
#### Returns nothing.
def test_run_layer_turns_foreign_reason_prefix_into_error_result():
    ## Reason that belongs to a different layer.
    reason = Reason(code="url_brand.typosquat", effect=Effect.RAISES, text="Looks like a brand")

    ## Result of the layer.
    result = _run(
        _manifest(),
        _returning(LayerOutcome(score=50.0, reasons=[reason])),
        _layer_input(),
        _fake_clock(STARTED_AT, FINISHED_AT),
    )

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.reasons == []
    assert result.error is not None
    assert result.error.startswith("ValidationError:")
    assert "url_test." in result.error


#### Builds a reason of the test layer inside the assessment.
#### Needs fields: text and params of the reason; text is "hit" by default.
#### Returns the Reason; the contract may refuse the fields with a ValidationError.
def _reason(**fields: Any) -> Reason:
    return Reason(**{"code": "url_test.hit", "effect": Effect.RAISES, "text": "hit", **fields})


#### Builds a valid reason of the test layer and then writes NaN to its params.
#### Needs nothing.
#### Returns the changed Reason.
def _reason_changed_to_nan() -> Reason:
    ## Valid reason, changed below.
    reason = _reason()
    reason.params["x"] = math.nan
    return reason


#### Checks that a value the database cannot store makes the layer fail with a description.
#### Needs make_outcome: function building the outcome with the value, called inside the
#### assessment (parametrized).
#### Returns nothing.
@pytest.mark.parametrize(
    "make_outcome",
    [
        pytest.param(lambda: LayerOutcome(80.0, features={"x": math.nan}), id="nan_feature"),
        pytest.param(lambda: LayerOutcome(80.0, features={"x": math.inf}), id="inf_feature"),
        pytest.param(lambda: LayerOutcome(80.0, features={"x": "a\x00"}), id="nul_feature_value"),
        pytest.param(lambda: LayerOutcome(80.0, features={"a\x00": 1}), id="nul_feature_key"),
        pytest.param(lambda: LayerOutcome(80.0, [_reason(params={"x": math.nan})]), id="nan_param"),
        pytest.param(
            lambda: LayerOutcome(80.0, [_reason(params={"x": -math.inf})]), id="inf_param"
        ),
        pytest.param(
            lambda: LayerOutcome(80.0, [_reason(params={"x": "a\x00"})]), id="nul_param_value"
        ),
        pytest.param(
            lambda: LayerOutcome(80.0, [_reason(params={"a\x00": 1})]), id="nul_param_key"
        ),
        pytest.param(lambda: LayerOutcome(80.0, [_reason(text="a\x00")]), id="nul_reason_text"),
        pytest.param(lambda: LayerOutcome(80.0, [_reason_changed_to_nan()]), id="changed_reason"),
        pytest.param(
            lambda: LayerOutcome(80.0, artifact_versions={"model": "a\x00"}),
            id="nul_artifact_version",
        ),
        pytest.param(
            lambda: LayerOutcome(80.0, artifact_versions={"a\x00": "v1"}), id="nul_artifact_name"
        ),
        pytest.param(lambda: LayerOutcome(80.0, produced={"x": "a\x00"}), id="nul_produced_value"),
        pytest.param(lambda: LayerOutcome(80.0, produced={"a\x00": "x"}), id="nul_produced_key"),
        pytest.param(lambda: LayerOutcome(80.0, final_url="a\x00"), id="nul_final_url"),
        pytest.param(lambda: LayerOutcome(80.0, evidence="a\x00"), id="nul_evidence"),
    ],
)
def test_run_layer_turns_unstorable_value_into_error_result(
    make_outcome: Callable[[], LayerOutcome],
):
    #### Builds the outcome the way a layer does.
    #### Needs layer_input: input of the scan (unused).
    #### Returns the LayerOutcome.
    async def assess(layer_input: LayerInput) -> LayerOutcome:
        return make_outcome()

    ## Result of the layer.
    result = _run(_manifest(), assess, _layer_input(), _fake_clock(STARTED_AT, FINISHED_AT))

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.error is not None
    assert result.error.startswith("ValidationError: ")
    assert "\x00" not in result.error


#### Checks that an exception with U+0000 in its message keeps its name and message.
#### Needs no parameters.
#### Returns nothing.
def test_run_layer_keeps_exception_message_with_nul():
    #### Fails with a message taken from a page.
    #### Needs layer_input: input of the scan (unused).
    #### Raises RuntimeError at once.
    #### Returns nothing.
    async def failing(layer_input: LayerInput) -> LayerOutcome:
        ### Always: simulate a failure inside the layer.
        raise RuntimeError("bad title: a\x00b")

    ## Result of the layer.
    result = _run(_manifest(), failing, _layer_input(), _fake_clock(STARTED_AT, FINISHED_AT))

    assert result is not None
    assert result.status is Status.ERROR
    assert result.score is None
    assert result.error == r"RuntimeError: bad title: a\x00b"
