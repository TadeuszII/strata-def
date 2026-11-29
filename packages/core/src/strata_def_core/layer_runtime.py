from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from strata_def_contracts import (
    LayerInput,
    LayerManifest,
    LayerResult,
    Reason,
    ResultSource,
    Role,
    SkipReason,
    Status,
)


##### What the assessment logic of a layer returns: only the fields the layer decides on.
##### run_layer turns it into a LayerResult and adds identity, status and timing.
@dataclass(frozen=True)
class LayerOutcome:
    ## Raw risk score 0-100; None for a collector layer or when the layer does not apply.
    score: float | None
    ## Explanations of the score; each code starts with "<layer_id>.".
    reasons: list[Reason] = field(default_factory=list)
    ## Flat summary of the layer's features: numbers, flags or short texts.
    features: dict[str, bool | int | float | str] = field(default_factory=dict)
    ## Whether the layer does not apply to this target (e.g. domain checks for a platform page).
    not_applicable: bool = False
    ## Whether the score was computed without part of the data (e.g. an external query hit its
    ## own limit).
    partial: bool = False
    ## Versions of artifacts used, e.g. {"model": "url-model-v1"}.
    artifact_versions: dict[str, str] = field(default_factory=dict)
    ## Reference to raw data gathered by the layer, for replay and audit; None when absent.
    evidence: str | None = None
    ## Full final address found by a collector layer; None for other layers.
    final_url: str | None = None
    ## Data produced by a collector layer, e.g. {"snapshot_id": "..."}; None for other layers.
    produced: dict[str, str] | None = None


## Assessment function of a layer: reads the scan input and returns the layer's outcome.
## Always async, because network layers wait for I/O and layers run in parallel.
type Assess = Callable[[LayerInput], Awaitable[LayerOutcome]]

## Function returning the current moment with a time zone.
type Clock = Callable[[], datetime]


#### Returns the current moment in UTC.
#### Needs nothing.
#### Reads the system clock with the UTC time zone attached.
#### Returns an aware datetime.
def utc_now() -> datetime:
    return datetime.now(UTC)


#### Runs the assessment of one layer for one scan and builds its LayerResult.
#### Needs manifest: the layer's manifest (id, version, role); assess: the layer's async
#### assessment function; layer_input: input of the scan; clock: function returning the
#### current aware datetime, utc_now by default.
#### Skips a layer disabled for the scan, reports a deadline that passed before the start,
#### otherwise awaits assess between two clock readings and turns its outcome or exception
#### into a result. Only Exception is caught: asyncio.CancelledError, used by the
#### orchestrator to stop a layer at the deadline, passes through. The deadline itself is not
#### enforced here; the aggregator writes the timeout result.
#### Returns the LayerResult, or None when the layer is disabled for this scan (the
#### aggregator writes that skipped result).
async def run_layer(
    manifest: LayerManifest,
    assess: Assess,
    layer_input: LayerInput,
    clock: Clock = utc_now,
) -> LayerResult | None:
    ### The layer is disabled for this scan: leave the job without a result.
    if manifest.id in layer_input.disabled_layers:
        return None
    ## Moment the layer started.
    started_at = clock()
    ### The deadline passed before the start: report the skip without assessing.
    if started_at >= layer_input.deadline_at:
        return _deadline_passed_result(manifest, layer_input, started_at)
    ### Run the assessment; any ordinary exception becomes an error result.
    try:
        ## Outcome returned by the layer's logic.
        outcome = await assess(layer_input)
    ### The assessment raised an exception: report it as an error, do not raise it further.
    except Exception as exc:
        return _error_result(manifest, layer_input, started_at, clock(), _describe(exc))
    ## Moment the layer finished.
    finished_at = clock()
    return _result_from_outcome(manifest, layer_input, outcome, started_at, finished_at)


#### Builds the result of a layer that saw the deadline already passed.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; now: moment of the
#### check, used as both start and finish.
#### Fills status "skipped" with skip_reason "deadline_passed" and zero latency.
#### Returns the LayerResult.
def _deadline_passed_result(
    manifest: LayerManifest, layer_input: LayerInput, now: datetime
) -> LayerResult:
    return _build_result(
        manifest,
        layer_input,
        now,
        now,
        status=Status.SKIPPED,
        skip_reason=SkipReason.DEADLINE_PASSED,
    )


#### Turns the outcome of the layer's logic into a checked LayerResult.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; outcome: what the
#### layer returned; started_at and finished_at: aware moments around the assessment.
#### Builds the result from the outcome fields, then checks the score against the layer's
#### role. A result the contract rejects, or one that breaks the role rule, is a bug in the
#### layer and becomes an error result instead of an exception.
#### Returns the LayerResult.
def _result_from_outcome(
    manifest: LayerManifest,
    layer_input: LayerInput,
    outcome: LayerOutcome,
    started_at: datetime,
    finished_at: datetime,
) -> LayerResult:
    ### Build the result; the contract validates it on creation.
    try:
        ## Result built from the outcome.
        result = _build_result(
            manifest, layer_input, started_at, finished_at, **_outcome_fields(outcome)
        )
    ### The contract rejected the result (pydantic's ValidationError is a ValueError).
    except ValueError as exc:
        return _error_result(manifest, layer_input, started_at, finished_at, _describe(exc))
    ## Description of the broken role rule, or None when the result fits the role.
    violation = _role_violation(manifest.role, result)
    ### The result does not fit the layer's role: replace it with an error result.
    if violation is not None:
        return _error_result(manifest, layer_input, started_at, finished_at, violation)
    return result


#### Picks the result fields that come from the layer's outcome.
#### Needs outcome: what the layer returned.
#### A layer that does not apply gets status "skipped" with skip_reason "not_applicable",
#### keeping only its reasons and features, and score None whatever the outcome said;
#### otherwise status "ok" with every field of the outcome.
#### Returns a dict of LayerResult field names to values.
def _outcome_fields(outcome: LayerOutcome) -> dict[str, Any]:
    ### The layer does not apply to this target: skipped, no score.
    if outcome.not_applicable:
        return {
            "status": Status.SKIPPED,
            "skip_reason": SkipReason.NOT_APPLICABLE,
            "reasons": outcome.reasons,
            "features": outcome.features,
        }
    ### The layer assessed the target: ok with the whole outcome.
    else:
        return {
            "status": Status.OK,
            "score": outcome.score,
            "reasons": outcome.reasons,
            "features": outcome.features,
            "partial": outcome.partial,
            "artifact_versions": outcome.artifact_versions,
            "evidence": outcome.evidence,
            "final_url": outcome.final_url,
            "produced": outcome.produced,
        }


#### Checks the score of a result against the role of its layer.
#### Needs role: the layer's role from the manifest; result: the built LayerResult.
#### The contract does not know the role, so this rule lives here: a successful assessor
#### must have a score, a collector never has one.
#### Returns a description of the broken rule, or None when the result fits the role.
def _role_violation(role: Role, result: LayerResult) -> str | None:
    ### An assessor finished with status ok but without a score.
    if role is Role.ASSESSOR and result.status is Status.OK and result.score is None:
        return "assessor layer returned status 'ok' without a score"
    ### A collector returned a score.
    elif role is Role.COLLECTOR and result.score is not None:
        return "collector layer returned a score"
    ### The result fits the role.
    else:
        return None


#### Builds the error result of a layer.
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
    return _build_result(
        manifest, layer_input, started_at, finished_at, status=Status.ERROR, error=error
    )


#### Builds a LayerResult with the fields every result of a layer shares.
#### Needs manifest: the layer's manifest; layer_input: input of the scan; started_at and
#### finished_at: aware moments around the layer's work; fields: outcome-specific
#### LayerResult fields (status, score, reasons, ...).
#### Adds scan_id, layer id and version, source "layer", late False and timing; the contract
#### validates the result and raises pydantic.ValidationError when a rule is broken.
#### Returns the LayerResult.
def _build_result(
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
        source=ResultSource.LAYER,
        late=False,
        started_at=started_at,
        finished_at=finished_at,
        # Whole milliseconds, rounded down.
        latency_ms=(finished_at - started_at) // timedelta(milliseconds=1),
        **fields,
    )


#### Describes an exception for the error field of a result.
#### Needs exc: the caught exception.
#### Joins the exception class name and its message.
#### Returns text in the form "<ExceptionName>: <message>".
def _describe(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"
