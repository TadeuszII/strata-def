import asyncio

import pytest
from strata_def_aggregator.judges.weights import WeightsJudge, load_weights_judge
from strata_def_aggregator.orchestrator import LayerEntry, ScanOutcome, run_scan
from strata_def_contracts import Origin, ResultSource, Status, Verdict, VerdictValue
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings
from url_lexical.layer import MANIFEST, run


#### Provides the weights judge built from the repository file with default thresholds.
#### Needs monkeypatch: pytest's environment patcher.
#### Removes the threshold variables, then loads the judge.
#### Returns the WeightsJudge.
@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> WeightsJudge:
    monkeypatch.delenv("JUDGE_WARN_FROM", raising=False)
    monkeypatch.delenv("JUDGE_BLOCK_FROM", raising=False)
    return load_weights_judge()


#### Scans an address end to end with the real url_lexical layer and the given judge.
#### Needs url: the address; judge: the weights judge.
#### Builds the scan input with default settings and runs the orchestrator in a fresh loop.
#### Returns the ScanOutcome.
def _scan(url: str, judge: WeightsJudge) -> ScanOutcome:
    ## Input of the scan.
    layer_input = build_layer_input(url, Origin.MANUAL, ScanSettings())
    return asyncio.run(run_scan(layer_input, [LayerEntry(MANIFEST, run)], judge))


#### Checks the full flow for a look-alike address: the url_lexical result reaches the
#### verdict and the verdict matches the thresholds for its score.
#### Needs judge: the weights judge fixture.
#### Returns nothing.
def test_scan_flow_scores_lookalike_address(judge: WeightsJudge):
    ## Outcome of the scan.
    outcome = _scan("https://paypa1.co.uk/login?session=abc", judge)

    ## The only layer result.
    (result,) = outcome.results
    assert result.layer_id == "url_lexical"
    assert result.source is ResultSource.LAYER
    assert result.status is Status.OK
    assert result.score is not None
    ## Verdict of the scan.
    verdict = outcome.verdict
    assert verdict is not None
    assert verdict.scan_id == result.scan_id
    assert verdict.risk == result.score
    assert verdict.verdict is judge.thresholds.verdict_for(result.score)
    assert [s.layer_id for s in verdict.layers] == ["url_lexical"]
    assert verdict.layers[0].reasons == result.reasons
    assert verdict.missing_layers == []
    assert Verdict.model_validate_json(verdict.model_dump_json()) == verdict


#### Checks the full flow for a plain address: the verdict is ALLOW.
#### Needs judge: the weights judge fixture.
#### Returns nothing.
def test_scan_flow_allows_plain_address(judge: WeightsJudge):
    ## Outcome of the scan.
    outcome = _scan("https://example.com/", judge)

    assert outcome.verdict is not None
    assert outcome.verdict.verdict is VerdictValue.ALLOW
    assert outcome.verdict.risk == outcome.results[0].score
