import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from strata_def_contracts import (
    LayerInput,
    LayerManifest,
    LayerResult,
    ResultSource,
    SkipReason,
    Status,
    Verdict,
)
from strata_def_core.layer_runtime import Clock, utc_now

## Entry point of a layer: takes the scan input and returns its result, or None when the
## layer is disabled for the scan.
type LayerRun = Callable[[LayerInput], Awaitable[LayerResult | None]]

## Judge: turns the layer results of a scan into a verdict, or None when it cannot decide.
type Judge = Callable[[list[LayerResult], Clock], Verdict | None]


##### One layer known to the orchestrator: its manifest and its entry point. The orchestrator
##### never imports layers; the caller passes the entries in.
@dataclass(frozen=True)
class LayerEntry:
    ## Manifest of the layer (id, version, needs).
    manifest: LayerManifest
    ## The layer's run function.
    run: LayerRun


##### What one scan produced: every layer result, the verdict and the time the judge worked.
@dataclass(frozen=True)
class ScanOutcome:
    ## One result per layer, in the order of the layer list given to run_scan.
    results: list[LayerResult]
    ## Verdict of the judge; None means the scan failed because no layer gave a score.
    verdict: Verdict | None
    ## Time the judge worked, in whole milliseconds rounded down; 0 or more.
    judge_latency_ms: int


#### Runs one scan: every layer in parallel until the deadline, then the judge.
#### Needs layer_input: input of the scan; layers: the layers to run, in result order; judge:
#### function deciding the verdict from the results; clock: function returning the current
#### aware datetime, utc_now by default.
#### Writes the results of layers that must not run, runs the others in parallel until
#### layer_input.deadline_at, puts all results back in layer order and asks the judge, measuring
#### its time with the same clock.
#### Returns the ScanOutcome.
async def run_scan(
    layer_input: LayerInput,
    layers: list[LayerEntry],
    judge: Judge,
    clock: Clock = utc_now,
) -> ScanOutcome:
    ## Result written instead of running the layer, or None for a layer that runs; one per
    ## layer, in layer order.
    skipped = [_skip_result(entry, layer_input, clock) for entry in layers]
    ## Layers that run in this scan.
    to_run = [entry for entry, skip in zip(layers, skipped, strict=True) if skip is None]
    ## Results of the layers that ran, in the order of to_run.
    ran = iter(await _run_until_deadline(to_run, layer_input, clock))
    ## Results of all layers, in layer order.
    results = [skip if skip is not None else next(ran) for skip in skipped]
    ## Moment the judge was asked.
    judge_started_at = clock()
    ## Verdict of the judge, or None when it cannot decide.
    verdict = judge(results, clock)
    ## Time between the two clock readings around the judge.
    judge_time = clock() - judge_started_at
    return ScanOutcome(
        results=results,
        verdict=verdict,
        # The system clock may be set back while the judge works; that counts as no time.
        judge_latency_ms=max(0, judge_time // timedelta(milliseconds=1)),
    )


#### Decides whether a layer is left out of the scan and writes its result if so.
#### Needs entry: the layer; layer_input: input of the scan; clock: the scan clock.
#### A layer listed in disabled_layers is skipped as "disabled"; a layer that needs the
#### snapshot while the input has no artifacts is skipped as "dependency_failed".
#### Returns the skipped LayerResult written by the aggregator, or None when the layer runs.
def _skip_result(entry: LayerEntry, layer_input: LayerInput, clock: Clock) -> LayerResult | None:
    ## Reason the layer is left out, or None when it runs.
    reason: SkipReason | None = None
    ### The layer is disabled for this scan.
    if entry.manifest.id in layer_input.disabled_layers:
        reason = SkipReason.DISABLED
    ### The layer needs the Scraper snapshot, which this scan does not have.
    elif "snapshot" in entry.manifest.needs and layer_input.artifacts is None:
        reason = SkipReason.DEPENDENCY_FAILED
    ### The layer has everything it needs: it runs.
    else:
        return None
    ## Moment the skip was decided, used as both start and finish.
    now = clock()
    return _aggregator_result(
        entry.manifest, layer_input, now, now, status=Status.SKIPPED, skip_reason=reason
    )


#### Runs layers in parallel and collects their results until the deadline.
#### Needs entries: the layers to run; layer_input: input of the scan; clock: the scan clock.
#### Starts one asyncio task per layer, waits until all finish or deadline_at passes (time left
#### counted from the clock), cancels the unfinished tasks and waits for the cancellation to
#### end. Each unfinished layer gets a timeout result.
#### Returns one LayerResult per entry, in the order of entries.
async def _run_until_deadline(
    entries: list[LayerEntry], layer_input: LayerInput, clock: Clock
) -> list[LayerResult]:
    ### No layer runs: nothing to wait for.
    if not entries:
        return []
    ## Moment the layers were started.
    started_at = clock()
    ## One running task per layer, in the order of entries.
    tasks = [asyncio.create_task(_run_entry(entry, layer_input, clock)) for entry in entries]
    ## Seconds left until the deadline; zero when it has already passed.
    time_left = max(0.0, (layer_input.deadline_at - started_at).total_seconds())
    ## Tasks that finished before the deadline.
    done, pending = await asyncio.wait(tasks, timeout=time_left)
    await _cancel(pending)
    return [
        task.result() if task in done else _timeout_result(entry.manifest, layer_input, started_at)
        for entry, task in zip(entries, tasks, strict=True)
    ]


#### Runs one layer and makes sure it gives a result.
#### Needs entry: the layer; layer_input: input of the scan; clock: the scan clock.
#### Awaits the layer's run function between two clock readings. An exception from run is a
#### failure of this layer only and becomes an error result; only Exception is caught, so
#### asyncio.CancelledError, used to stop the layer at the deadline, passes through. A layer
#### that runs here is never disabled, so None from it is a programming error and becomes an
#### error result as well.
#### Returns the LayerResult.
async def _run_entry(entry: LayerEntry, layer_input: LayerInput, clock: Clock) -> LayerResult:
    ## Moment the layer was started.
    started_at = clock()
    ### Run the layer; an ordinary exception must not stop the other layers.
    try:
        ## What the layer returned.
        result = await entry.run(layer_input)
    ### The layer's run function raised: report it as this layer's error.
    except Exception as exc:
        return _error_result(
            entry.manifest, layer_input, started_at, clock(), f"{type(exc).__name__}: {exc}"
        )
    ### The layer gave no result although it is not disabled: report a programming error.
    if result is None:
        return _error_result(
            entry.manifest,
            layer_input,
            started_at,
            clock(),
            "layer returned no result although it is not disabled for this scan",
        )
    ### The layer gave its result: pass it on.
    else:
        return result


#### Builds the error result the aggregator writes for a layer that failed to give a result.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; started_at and
#### finished_at: aware moments around the attempt; error: details for logs and the admin
#### panel.
#### Fills status "error" with score None and the given details.
#### Returns the LayerResult.
def _error_result(
    manifest: LayerManifest,
    layer_input: LayerInput,
    started_at: datetime,
    finished_at: datetime,
    error: str,
) -> LayerResult:
    return _aggregator_result(
        manifest, layer_input, started_at, finished_at, status=Status.ERROR, error=error
    )


#### Cancels unfinished layer tasks and waits until they stop.
#### Needs tasks: the tasks still running at the deadline.
#### Requests cancellation of each task, then gathers them, ignoring what they raise, so no
#### task outlives the scan.
#### Returns nothing.
async def _cancel(tasks: set[asyncio.Task[LayerResult]]) -> None:
    ### Request cancellation of each task.
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


#### Builds the result of a layer that did not finish before the deadline.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; started_at: moment
#### the layer was started.
#### Fills status "timeout" with score None; the finish is the deadline, or the start when
#### the layer was started after the deadline.
#### Returns the LayerResult.
def _timeout_result(
    manifest: LayerManifest, layer_input: LayerInput, started_at: datetime
) -> LayerResult:
    return _aggregator_result(
        manifest,
        layer_input,
        started_at,
        max(started_at, layer_input.deadline_at),
        status=Status.TIMEOUT,
    )


#### Builds a LayerResult written by the aggregator on behalf of a layer.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; started_at and
#### finished_at: aware moments of the layer's work; fields: outcome-specific LayerResult
#### fields (status, skip_reason, error).
#### Adds scan_id, layer id and version, source "aggregator" and timing; the contract
#### validates the result.
#### Returns the LayerResult.
def _aggregator_result(
    manifest: LayerManifest,
    layer_input: LayerInput,
    started_at: datetime,
    finished_at: datetime,
    **fields: Any,
) -> LayerResult:
    return LayerResult(
        scan_id=layer_input.scan_id,
        layer_id=manifest.id,
        layer_version=manifest.version,
        source=ResultSource.AGGREGATOR,
        started_at=started_at,
        finished_at=finished_at,
        # Whole milliseconds, rounded down.
        latency_ms=(finished_at - started_at) // timedelta(milliseconds=1),
        **fields,
    )
