import asyncio
import time
from datetime import UTC, datetime, timedelta

from strata_def_aggregator.judges.weights import WeightsJudge
from strata_def_aggregator.orchestrator import LayerEntry, ScanOutcome, run_scan
from strata_def_contracts import (
    Artifacts,
    LayerInput,
    LayerManifest,
    LayerResult,
    Origin,
    ResultSource,
    Role,
    SkipReason,
    Status,
    Verdict,
)
from strata_def_core.layer_runtime import Clock, LayerOutcome, run_layer
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings

## Address scanned in the tests.
URL = "https://paypa1.co.uk/login?session=abc"


##### Judge used in orchestrator tests: records the results it received and decides nothing.
class RecordingJudge:
    #### Prepares an empty record.
    #### Needs nothing.
    #### Returns nothing.
    def __init__(self) -> None:
        ## Result lists received, one per call.
        self.calls: list[list[LayerResult]] = []

    #### Records the results and returns no verdict.
    #### Needs results: layer results of the scan; clock: the scan clock (unused).
    #### Returns None.
    def __call__(self, results: list[LayerResult], clock: Clock) -> Verdict | None:
        self.calls.append(results)
        return None


#### Builds a manifest of a fake assessor layer.
#### Needs layer_id: id of the layer; needs: data the layer depends on, none by default.
#### Returns the LayerManifest.
def _manifest(layer_id: str, needs: tuple[str, ...] = ()) -> LayerManifest:
    return LayerManifest(
        id=layer_id,
        name=f"Fake {layer_id}",
        latin="Stratum fictum",
        part="I",
        role=Role.ASSESSOR,
        version="0.0.1",
        needs=list(needs),
        description="Fake layer used in orchestrator tests.",
        reason_codes=[],
    )


#### Builds a fake layer that waits, then returns a score, going through run_layer.
#### Needs layer_id: id of the layer; delay: seconds the layer works; score: score it
#### returns; calls: list to which each received input is added; needs: data the layer
#### depends on; error: exception the layer raises after the delay, or None; cancelled: list
#### to which True is added when the layer is cancelled, or None.
#### Returns the LayerEntry.
def _fake_layer(
    layer_id: str,
    delay: float = 0.0,
    score: float = 10.0,
    calls: list[LayerInput] | None = None,
    needs: tuple[str, ...] = (),
    error: Exception | None = None,
    cancelled: list[bool] | None = None,
) -> LayerEntry:
    ## Manifest of the fake layer.
    manifest = _manifest(layer_id, needs)

    #### Waits, then returns the fixed score or raises the given error.
    #### Needs layer_input: input of the scan.
    #### Records the input, sleeps for delay and records a cancellation if one arrives.
    #### Returns the LayerOutcome with the fixed score.
    async def assess(layer_input: LayerInput) -> LayerOutcome:
        ### A call list was given: record the input.
        if calls is not None:
            calls.append(layer_input)
        ### Work for the given time.
        try:
            await asyncio.sleep(delay)
        ### The orchestrator cancelled the layer: record it and let the cancellation through.
        except asyncio.CancelledError:
            ### A cancellation list was given: record the cancellation.
            if cancelled is not None:
                cancelled.append(True)
            raise
        ### An error was given: fail the way a broken layer would.
        if error is not None:
            raise error
        return LayerOutcome(score=score)

    #### Runs the fake layer through the shared runtime.
    #### Needs layer_input: input of the scan.
    #### Returns the LayerResult, or None when the layer is disabled.
    async def run(layer_input: LayerInput) -> LayerResult | None:
        return await run_layer(manifest, assess, layer_input)

    return LayerEntry(manifest=manifest, run=run)


#### Builds the input of a scan whose deadline is a given time from now.
#### Needs deadline_s: seconds from now to deadline_at; disabled_layers: ids of layers
#### disabled for the scan.
#### Uses build_layer_input with settings whose layer time is deadline_s.
#### Returns the LayerInput.
def _layer_input(deadline_s: float = 1.0, disabled_layers: tuple[str, ...] = ()) -> LayerInput:
    ## Time budget with the requested layer time and a one-second judge reserve.
    settings = ScanSettings(
        scan_timeout_s=deadline_s + 1.0, layer_deadline_s=deadline_s, judge_reserve_s=1.0
    )
    return build_layer_input(URL, Origin.MANUAL, settings, disabled_layers=disabled_layers)


#### Runs a scan to completion in a fresh event loop.
#### Needs layer_input: input of the scan; layers: the layers; judge: the judge, a new
#### RecordingJudge by default.
#### Returns the ScanOutcome.
def _scan(
    layer_input: LayerInput, layers: list[LayerEntry], judge: RecordingJudge | None = None
) -> ScanOutcome:
    return asyncio.run(run_scan(layer_input, layers, judge or RecordingJudge()))


#### Checks that layers run in parallel.
#### Needs no parameters.
#### Runs two layers of 0.2 s each and measures the whole scan.
#### Returns nothing.
def test_run_scan_runs_layers_in_parallel():
    ## Moment before the scan, in monotonic seconds.
    start = time.monotonic()

    ## Outcome of the scan.
    outcome = _scan(
        _layer_input(),
        [_fake_layer("layer_a", delay=0.2), _fake_layer("layer_b", delay=0.2)],
    )

    ## Duration of the whole scan, in seconds.
    elapsed = time.monotonic() - start
    assert elapsed < 0.35
    assert [r.status for r in outcome.results] == [Status.OK, Status.OK]


#### Checks that a layer slower than the deadline gets a timeout and a fast one keeps its
#### result.
#### Needs no parameters.
#### Runs a 5-second layer and a 0.05-second layer with the deadline 0.3 s from now.
#### Returns nothing.
def test_run_scan_times_out_slow_layer_and_keeps_fast_one():
    ## Cancellations seen by the slow layer.
    cancelled: list[bool] = []
    ## Input with a near deadline.
    layer_input = _layer_input(deadline_s=0.3)
    ## Moment before the scan, in monotonic seconds.
    start = time.monotonic()

    ## Outcome of the scan.
    outcome = _scan(
        layer_input,
        [
            _fake_layer("slow", delay=5.0, cancelled=cancelled),
            _fake_layer("fast", delay=0.05, score=33.0),
        ],
    )

    ## Results of the slow and the fast layer.
    slow, fast = outcome.results
    assert time.monotonic() - start < 1.0
    assert cancelled == [True]
    assert slow.status is Status.TIMEOUT
    assert slow.source is ResultSource.AGGREGATOR
    assert slow.score is None
    assert slow.layer_id == "slow"
    assert slow.layer_version == "0.0.1"
    assert slow.scan_id == layer_input.scan_id
    assert slow.started_at.tzinfo is not None
    assert slow.started_at <= slow.finished_at == layer_input.deadline_at
    assert slow.latency_ms == (slow.finished_at - slow.started_at).total_seconds() * 1000 // 1
    assert fast.status is Status.OK
    assert fast.source is ResultSource.LAYER
    assert fast.score == 33.0


#### Checks that a disabled layer is skipped as "disabled" without being run.
#### Needs no parameters.
#### Disables one of two layers and counts the calls it received.
#### Returns nothing.
def test_run_scan_skips_disabled_layer_without_running():
    ## Inputs the disabled layer received.
    calls: list[LayerInput] = []
    ## Input with the layer disabled.
    layer_input = _layer_input(disabled_layers=("off",))

    ## Outcome of the scan.
    outcome = _scan(layer_input, [_fake_layer("off", calls=calls), _fake_layer("on")])

    ## Result of the disabled layer.
    skipped = outcome.results[0]
    assert calls == []
    assert skipped.status is Status.SKIPPED
    assert skipped.skip_reason is SkipReason.DISABLED
    assert skipped.source is ResultSource.AGGREGATOR
    assert skipped.score is None
    assert skipped.scan_id == layer_input.scan_id
    assert skipped.latency_ms == 0
    assert outcome.results[1].status is Status.OK


#### Checks that a layer needing the snapshot is skipped as "dependency_failed" without being
#### run when the scan has no artifacts.
#### Needs no parameters.
#### Runs a layer with needs [snapshot] on input without artifacts and counts its calls.
#### Returns nothing.
def test_run_scan_skips_snapshot_layer_without_artifacts():
    ## Inputs the snapshot layer received.
    calls: list[LayerInput] = []

    ## Outcome of the scan.
    outcome = _scan(_layer_input(), [_fake_layer("content", calls=calls, needs=("snapshot",))])

    ## Result of the snapshot layer.
    skipped = outcome.results[0]
    assert calls == []
    assert skipped.status is Status.SKIPPED
    assert skipped.skip_reason is SkipReason.DEPENDENCY_FAILED
    assert skipped.source is ResultSource.AGGREGATOR


#### Checks that a layer needing the snapshot runs when the scan has artifacts.
#### Needs no parameters.
#### Adds artifacts to the input and runs a layer with needs [snapshot].
#### Returns nothing.
def test_run_scan_runs_snapshot_layer_with_artifacts():
    ## Inputs the snapshot layer received.
    calls: list[LayerInput] = []
    ## Input without artifacts.
    plain_input = _layer_input()
    ## Same input with Scraper artifacts.
    layer_input = plain_input.model_copy(
        update={
            "artifacts": Artifacts(
                snapshot_id="snap-001",
                final_url=URL,
                final_target=plain_input.target,
                http_status=200,
                raw_html=None,
                rendered_dom=None,
                screenshot=None,
                favicon=None,
                navigation_chain=[],
                load_interrupted=False,
                fetched_at=datetime.now(UTC),
                fetcher="fake/0.0.1",
            )
        }
    )

    ## Outcome of the scan.
    outcome = _scan(layer_input, [_fake_layer("content", calls=calls, needs=("snapshot",))])

    assert len(calls) == 1
    assert outcome.results[0].status is Status.OK


#### Checks that a layer raising an exception gets an error result from run_layer.
#### Needs no parameters.
#### Runs a layer that raises RuntimeError.
#### Returns nothing.
def test_run_scan_reports_layer_exception_as_error():
    ## Outcome of the scan.
    outcome = _scan(_layer_input(), [_fake_layer("broken", error=RuntimeError("boom"))])

    ## Result of the broken layer.
    result = outcome.results[0]
    assert result.status is Status.ERROR
    assert result.source is ResultSource.LAYER
    assert result.error == "RuntimeError: boom"
    assert result.score is None


#### Checks that None from a layer that runs becomes an error result from the aggregator.
#### Needs no parameters.
#### Runs a layer whose run function returns None although it is not disabled.
#### Returns nothing.
def test_run_scan_turns_none_from_running_layer_into_error():
    #### Returns no result, as only a disabled layer may.
    #### Needs layer_input: input of the scan (unused).
    #### Returns None.
    async def run_none(layer_input: LayerInput) -> LayerResult | None:
        return None

    ## Input of the scan.
    layer_input = _layer_input()

    ## Outcome of the scan.
    outcome = _scan(layer_input, [LayerEntry(manifest=_manifest("silent"), run=run_none)])

    ## Result written for the silent layer.
    result = outcome.results[0]
    assert result.status is Status.ERROR
    assert result.source is ResultSource.AGGREGATOR
    assert result.layer_id == "silent"
    assert result.scan_id == layer_input.scan_id
    assert result.error is not None
    assert "no result" in result.error


#### Checks that an exception raised by a layer's run function (not its assess) becomes an
#### error result from the aggregator, while the other layers keep their results and the
#### verdict is still given.
#### Needs no parameters.
#### Runs a layer whose run raises ValueError next to a scored layer, with the weights judge.
#### Returns nothing.
def test_run_scan_turns_exception_from_run_into_error():
    #### Fails outside run_layer, the way a broken entry point would.
    #### Needs layer_input: input of the scan (unused).
    #### Raises ValueError at once.
    #### Returns nothing.
    async def run_raising(layer_input: LayerInput) -> LayerResult | None:
        ### Always: simulate a failure in the layer's entry point.
        raise ValueError("bad config")

    ## Input of the scan.
    layer_input = _layer_input()

    ## Outcome of the scan, judged by the weights judge.
    outcome = asyncio.run(
        run_scan(
            layer_input,
            [
                LayerEntry(manifest=_manifest("crashing"), run=run_raising),
                _fake_layer("healthy", score=55.0),
            ],
            WeightsJudge(),
        )
    )

    ## Results of the crashing and the healthy layer.
    crashing, healthy = outcome.results
    assert crashing.status is Status.ERROR
    assert crashing.source is ResultSource.AGGREGATOR
    assert crashing.error == "ValueError: bad config"
    assert crashing.score is None
    assert crashing.layer_id == "crashing"
    assert crashing.scan_id == layer_input.scan_id
    assert crashing.started_at.tzinfo is not None
    assert crashing.started_at <= crashing.finished_at
    assert healthy.status is Status.OK
    assert healthy.score == 55.0
    assert outcome.verdict is not None
    assert outcome.verdict.risk == 55.0
    assert outcome.verdict.missing_layers == ["crashing"]


#### Checks that results follow the order of the layer list, whatever order layers finish in
#### and whether they were skipped or run.
#### Needs no parameters.
#### Runs layers with decreasing delays, one disabled and one needing the snapshot.
#### Returns nothing.
def test_run_scan_keeps_layer_order():
    ## Layers in the order results are expected.
    layers = [
        _fake_layer("first", delay=0.15),
        _fake_layer("off"),
        _fake_layer("second", delay=0.05),
        _fake_layer("content", needs=("snapshot",)),
        _fake_layer("third", delay=0.0),
    ]

    ## Outcome of the scan.
    outcome = _scan(_layer_input(disabled_layers=("off",)), layers)

    assert [r.layer_id for r in outcome.results] == ["first", "off", "second", "content", "third"]


#### Checks that the judge receives all results and its answer becomes the verdict.
#### Needs no parameters.
#### Runs two layers with a recording judge that decides nothing.
#### Returns nothing.
def test_run_scan_passes_results_to_judge():
    ## Judge recording what it received.
    judge = RecordingJudge()

    ## Outcome of the scan.
    outcome = _scan(_layer_input(), [_fake_layer("layer_a"), _fake_layer("layer_b")], judge)

    assert judge.calls == [outcome.results]
    assert outcome.verdict is None


#### Checks that a scan without layers asks the judge with no results.
#### Needs no parameters.
#### Runs the scan with an empty layer list.
#### Returns nothing.
def test_run_scan_without_layers_gives_empty_results():
    ## Judge recording what it received.
    judge = RecordingJudge()

    ## Outcome of the scan.
    outcome = _scan(_layer_input(), [], judge)

    assert outcome.results == []
    assert judge.calls == [[]]


#### Checks that the time of the judge is measured with the scan clock in whole milliseconds.
#### Needs no parameters.
#### Uses a clock that moves only when the judge works, by 12.9 ms; no layers run.
#### Returns nothing.
def test_run_scan_measures_the_judge():
    ## Current moment of the clock, in a list so that the judge can move it.
    now = [datetime(2026, 12, 1, tzinfo=UTC)]

    #### Takes 12.9 ms and decides nothing.
    #### Needs results and clock (unused).
    #### Returns None.
    def slow_judge(results: list[LayerResult], clock: Clock) -> Verdict | None:
        now[0] += timedelta(microseconds=12_900)
        return None

    ## Outcome of the scan.
    outcome = asyncio.run(run_scan(_layer_input(), [], slow_judge, clock=lambda: now[0]))

    assert outcome.judge_latency_ms == 12
