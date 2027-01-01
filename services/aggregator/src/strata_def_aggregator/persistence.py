import uuid
from datetime import UTC
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from strata_def_contracts import JudgeInfo, LayerResult, LayerSummary, Verdict
from strata_def_core.db import LayerResultRow, VerdictRow
from strata_def_core.scan_input import parse_target

from strata_def_aggregator.orchestrator import ScanOutcome

# This module owns the tables layer_results and verdicts. Every function works in the session it
# gets; the caller opens and commits the transaction.


#### Saves what a scan produced: one row per layer and, when there is a verdict, its row.
#### Needs session: open session with a transaction, in which the scan row already exists or is
#### visible; outcome: result of run_scan.
#### Adds the rows to the session and sends them to the database; nothing is committed here.
#### Returns nothing.
async def save_outcome(session: AsyncSession, outcome: ScanOutcome) -> None:
    session.add_all([_layer_result_row(result) for result in outcome.results])
    ### The judge decided: save its verdict as well.
    if outcome.verdict is not None:
        session.add(_verdict_row(outcome.verdict, outcome.judge_latency_ms))
    await session.flush()


#### Rebuilds the decisive verdict of a scan from the database.
#### Needs session: open session; scan_id: id of the scan.
#### Takes the layer order and the scores from layer_scores of the verdict, and the state, skip
#### reason and reasons from the results of the layers. Sub-scans are not stored, so subscan
#### stays None. The moment is converted to UTC, because the driver gives it in the time zone of
#### the server.
#### Returns the Verdict, equal to the one that was saved, or None when the scan has none.
async def load_verdict(session: AsyncSession, scan_id: uuid.UUID) -> Verdict | None:
    ## Decisive verdict of the scan, or None.
    row = await session.scalar(
        select(VerdictRow).where(VerdictRow.scan_id == scan_id, VerdictRow.is_decisive)
    )
    ### The scan has no verdict: there is nothing to rebuild.
    if row is None:
        return None
    ## Results of all layers of the scan.
    results = await session.scalars(select(LayerResultRow).where(LayerResultRow.scan_id == scan_id))
    ## Result of each layer by layer id.
    result_of = {result.layer_id: result for result in results}
    return Verdict(
        contract_version=row.contract_version,
        scan_id=row.scan_id,
        source=row.source,
        verdict=row.verdict,
        risk=row.risk,
        judge=_judge_info(row),
        layers=[_layer_summary(scores, result_of) for scores in row.layer_scores],
        navigation=row.navigation,
        missing_layers=row.missing_layers,
        decided_at=row.decided_at.astimezone(UTC),
    )


#### Turns the result of one layer into its database row.
#### Needs result: the layer result in the contract form.
#### Wraps the error text in an object, and stores the final address both in full and without
#### its parameters.
#### Returns the LayerResultRow, not yet added to a session.
def _layer_result_row(result: LayerResult) -> LayerResultRow:
    return LayerResultRow(
        scan_id=result.scan_id,
        contract_version=result.contract_version,
        layer_id=result.layer_id,
        layer_version=result.layer_version,
        artifact_versions=result.artifact_versions,
        source=result.source,
        status=result.status,
        skip_reason=result.skip_reason,
        score=result.score,
        reasons=[reason.model_dump(mode="json") for reason in result.reasons],
        features=result.features,
        final_url_full=result.final_url,
        final_url_redacted=_redacted(result.final_url),
        produced=result.produced,
        evidence_key=result.evidence,
        error=None if result.error is None else {"message": result.error},
        late=result.late,
        partial=result.partial,
        started_at=result.started_at,
        finished_at=result.finished_at,
        latency_ms=result.latency_ms,
    )


#### Removes userinfo, query and fragment from a final address.
#### Needs url: full final address, or None when the layer found none.
#### Returns the redacted address, or None when there is no address or it cannot be decomposed
#### (e.g. "about:blank").
def _redacted(url: str | None) -> str | None:
    ### The layer found no final address.
    if url is None:
        return None
    ### Decompose the address and take its redacted form.
    try:
        return parse_target(url).url_redacted
    ### The address cannot be decomposed, so no form of it is known to be free of parameters.
    except ValueError:
        return None


#### Turns a verdict into its database row, marked as the answer given to the user.
#### Needs verdict: the verdict of the judge; judge_latency_ms: time the judge worked, in
#### milliseconds.
#### Keeps the layer scores as a list, because PostgreSQL does not keep the order of the keys of
#### a JSON object. The columns with the input, raw answer and tokens of the judge stay empty.
#### Returns the VerdictRow, not yet added to a session.
def _verdict_row(verdict: Verdict, judge_latency_ms: int) -> VerdictRow:
    ## Judge that decided, or None for a verdict without a judge.
    judge = verdict.judge
    return VerdictRow(
        scan_id=verdict.scan_id,
        contract_version=verdict.contract_version,
        source=verdict.source,
        judge_id=judge.id if judge else None,
        judge_version=judge.version if judge else None,
        input_mode=judge.input_mode if judge else None,
        is_decisive=True,
        verdict=verdict.verdict,
        risk=verdict.risk,
        layer_scores=[
            layer.model_dump(include={"layer_id", "score", "score_calibrated"})
            for layer in verdict.layers
        ],
        missing_layers=verdict.missing_layers,
        navigation=verdict.navigation.model_dump(mode="json") if verdict.navigation else None,
        latency_ms=judge_latency_ms,
        decided_at=verdict.decided_at,
    )


#### Rebuilds the description of the judge from a verdict row.
#### Needs row: the verdict row; its three judge columns are all set or all empty.
#### Returns the JudgeInfo, or None for a verdict without a judge.
def _judge_info(row: VerdictRow) -> JudgeInfo | None:
    ### No judge decided this verdict.
    if row.judge_id is None:
        return None
    return JudgeInfo(id=row.judge_id, version=row.judge_version, input_mode=row.input_mode)


#### Rebuilds the summary of one layer.
#### Needs scores: one element of layer_scores (layer_id, score, score_calibrated); result_of:
#### result rows of the scan by layer id.
#### Returns the LayerSummary.
def _layer_summary(scores: dict[str, Any], result_of: dict[str, LayerResultRow]) -> LayerSummary:
    ## Result of the summarized layer.
    result = result_of[scores["layer_id"]]
    return LayerSummary(
        **scores,
        state=result.status,
        skip_reason=result.skip_reason,
        reasons=result.reasons,
    )
