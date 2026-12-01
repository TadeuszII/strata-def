import asyncio

import pytest
from strata_def_aggregator.judges.weights import WeightsJudge, load_weights_judge
from strata_def_aggregator.orchestrator import LayerEntry, ScanOutcome, run_scan
from strata_def_contracts import Origin, ResultSource, Status, Verdict, VerdictValue
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings
from url_brand.layer import MANIFEST as URL_BRAND_MANIFEST
from url_brand.layer import run as run_url_brand
from url_lexical.layer import MANIFEST as URL_LEXICAL_MANIFEST
from url_lexical.layer import run as run_url_lexical

## Layers of the running system, in the order of the composition root.
LAYERS = [
    LayerEntry(URL_LEXICAL_MANIFEST, run_url_lexical),
    LayerEntry(URL_BRAND_MANIFEST, run_url_brand),
]


#### Provides the weights judge built from the repository file with default thresholds.
#### Needs monkeypatch: pytest's environment patcher.
#### Removes the threshold variables, then loads the judge.
#### Returns the WeightsJudge.
@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> WeightsJudge:
    monkeypatch.delenv("JUDGE_WARN_FROM", raising=False)
    monkeypatch.delenv("JUDGE_BLOCK_FROM", raising=False)
    return load_weights_judge()


#### Scans an address end to end with the real url_lexical and url_brand layers.
#### Needs url: the address; judge: the weights judge.
#### Builds the scan input with default settings and runs the orchestrator in a fresh loop.
#### Returns the ScanOutcome.
def _scan(url: str, judge: WeightsJudge) -> ScanOutcome:
    ## Input of the scan.
    layer_input = build_layer_input(url, Origin.MANUAL, ScanSettings())
    return asyncio.run(run_scan(layer_input, LAYERS, judge))


#### Checks the full flow for a look-alike address: both layer results reach the verdict,
#### the risk is the mean of their scores (equal weights) and the verdict matches it.
#### Needs judge: the weights judge fixture.
#### Returns nothing.
def test_scan_flow_scores_lookalike_address(judge: WeightsJudge):
    ## Outcome of the scan.
    outcome = _scan("https://paypa1.co.uk/login?session=abc", judge)

    ## Result of every layer by its id.
    results = {result.layer_id: result for result in outcome.results}
    assert set(results) == {"url_lexical", "url_brand"}
    ### Check every layer result.
    for result in results.values():
        assert result.source is ResultSource.LAYER
        assert result.status is Status.OK
        assert result.score is not None
    assert results["url_brand"].reasons[0].code == "url_brand.homoglyph"
    ## Verdict of the scan.
    verdict = outcome.verdict
    assert verdict is not None
    ## Mean of the two scores.
    mean = (results["url_lexical"].score + results["url_brand"].score) / 2
    assert verdict.risk == pytest.approx(mean)
    assert verdict.verdict is judge.thresholds.verdict_for(verdict.risk)
    assert {s.layer_id for s in verdict.layers} == {"url_lexical", "url_brand"}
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
    assert [r.score for r in outcome.results] == [0.0, 0.0]


#### Checks the full flow for a brand hidden before "@": url_brand gives the in_userinfo
#### reason.
#### Needs judge: the weights judge fixture.
#### Returns nothing.
def test_scan_flow_reports_brand_in_userinfo(judge: WeightsJudge):
    ## Outcome of the scan.
    outcome = _scan("https://paypal.com@evil.com/login", judge)

    ## Result of the url_brand layer.
    (brand,) = [r for r in outcome.results if r.layer_id == "url_brand"]
    assert brand.status is Status.OK
    assert [r.code for r in brand.reasons] == ["url_brand.in_userinfo"]
    assert brand.reasons[0].params["matched"] == "paypal"
