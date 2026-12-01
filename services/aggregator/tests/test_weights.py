from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from strata_def_aggregator.judges.weights import (
    WEIGHTS_PATH,
    Thresholds,
    WeightsJudge,
    load_weights_judge,
)
from strata_def_contracts import (
    Effect,
    JudgeInputMode,
    LayerResult,
    Reason,
    ResultSource,
    SkipReason,
    Status,
    Verdict,
    VerdictSource,
    VerdictValue,
)

## Real UUID version 7 used as the id of the scan in tests.
SCAN_ID = "019a5e2b-6c00-7a3e-8f21-4b5c6d7e8f90"

## Moment the layers started in tests.
STARTED_AT = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)

## Moment the fake clock shows when the judge decides.
DECIDED_AT = STARTED_AT + timedelta(seconds=2)


#### Gives a fake clock that always shows DECIDED_AT.
#### Needs no parameters.
#### Returns the fixed moment.
def _clock() -> datetime:
    return DECIDED_AT


#### Removes the threshold variables from the environment before every test.
#### Needs monkeypatch: pytest's environment patcher.
#### Returns nothing.
@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("JUDGE_WARN_FROM", raising=False)
    monkeypatch.delenv("JUDGE_BLOCK_FROM", raising=False)


#### Builds a successful layer result with a score.
#### Needs layer_id: id of the layer; score: raw score 0-100; reasons: reasons of the score.
#### Returns the LayerResult.
def _ok(layer_id: str, score: float, reasons: list[Reason] | None = None) -> LayerResult:
    return LayerResult(
        scan_id=SCAN_ID,
        layer_id=layer_id,
        layer_version="1.0.0",
        source=ResultSource.LAYER,
        status=Status.OK,
        score=score,
        reasons=reasons or [],
        started_at=STARTED_AT,
        finished_at=STARTED_AT,
        latency_ms=0,
    )


#### Builds a layer result without a score.
#### Needs layer_id: id of the layer; status: outcome other than a scored "ok"; skip_reason:
#### set for a skipped result; source: who wrote the result.
#### Returns the LayerResult.
def _without_score(
    layer_id: str,
    status: Status,
    skip_reason: SkipReason | None = None,
    source: ResultSource = ResultSource.AGGREGATOR,
) -> LayerResult:
    return LayerResult(
        scan_id=SCAN_ID,
        layer_id=layer_id,
        layer_version="1.0.0",
        source=source,
        status=status,
        skip_reason=skip_reason,
        error="failed" if status is Status.ERROR else None,
        started_at=STARTED_AT,
        finished_at=STARTED_AT,
        latency_ms=0,
    )


#### Checks that the risk is the weighted mean with weights rescaled to add up to 1.
#### Needs no parameters.
#### Uses weights 1 and 3 for scores 20 and 60: (1*20 + 3*60) / 4 = 50.
#### Returns nothing.
def test_risk_is_weighted_mean_of_scores():
    ## Judge with two weighted layers.
    judge = WeightsJudge(weights={"layer_a": 1.0, "layer_b": 3.0})

    ## Verdict for the two scores.
    verdict = judge([_ok("layer_a", 20.0), _ok("layer_b", 60.0)], _clock)

    assert verdict is not None
    assert verdict.risk == 50.0


#### Checks that a layer without an entry gets the default weight.
#### Needs no parameters.
#### Uses a weight 3 for one layer and default 1 for the other: (3*80 + 1*0) / 4 = 60.
#### Returns nothing.
def test_layer_without_entry_gets_default_weight():
    ## Judge with one listed layer and default weight 1.
    judge = WeightsJudge(weights={"layer_a": 3.0}, default_weight=1.0)

    ## Verdict for the two scores.
    verdict = judge([_ok("layer_a", 80.0), _ok("unlisted", 0.0)], _clock)

    assert verdict is not None
    assert verdict.risk == 60.0


#### Checks that layers without a score do not lower the risk: their weight is left out
#### instead of counting them as 0.
#### Needs no parameters.
#### Gives one scored layer and four layers without a score, each with a large weight.
#### Returns nothing.
def test_missing_layers_do_not_lower_risk():
    ## Judge where the failed layers would dominate if counted.
    judge = WeightsJudge(weights={"scored": 1.0, "late": 5.0, "broken": 5.0, "off": 5.0, "na": 5.0})

    ## Verdict with only one usable score.
    verdict = judge(
        [
            _ok("scored", 80.0),
            _without_score("late", Status.TIMEOUT),
            _without_score("broken", Status.ERROR, source=ResultSource.LAYER),
            _without_score("off", Status.SKIPPED, SkipReason.DISABLED),
            _without_score("na", Status.SKIPPED, SkipReason.NOT_APPLICABLE, ResultSource.LAYER),
        ],
        _clock,
    )

    assert verdict is not None
    assert verdict.risk == 80.0
    assert verdict.verdict is VerdictValue.BLOCK


#### Checks that an "ok" result without a score (a collector) is not counted.
#### Needs no parameters.
#### Gives a collector result ok with score None next to a scored layer.
#### Returns nothing.
def test_ok_result_without_score_is_not_counted():
    ## Result of a collector layer: ok, no score.
    collector = _without_score("content_scraper", Status.OK, source=ResultSource.LAYER)

    ## Verdict for the collector and one scored layer.
    verdict = WeightsJudge()([collector, _ok("layer_a", 30.0)], _clock)

    assert verdict is not None
    assert verdict.risk == 30.0
    assert verdict.missing_layers == []


#### Checks that no usable score gives no verdict.
#### Needs results: layer results without any score.
#### Returns nothing.
@pytest.mark.parametrize(
    "results",
    [
        [],
        [_without_score("late", Status.TIMEOUT)],
        [
            _without_score("off", Status.SKIPPED, SkipReason.DISABLED),
            _without_score("content", Status.SKIPPED, SkipReason.DEPENDENCY_FAILED),
        ],
    ],
)
def test_no_scores_gives_no_verdict(results: list[LayerResult]):
    assert WeightsJudge()(results, _clock) is None


#### Checks the verdict at and around the default thresholds 40 and 70.
#### Needs score: risk of the single layer; expected: verdict for that risk.
#### Returns nothing.
@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (0.0, VerdictValue.ALLOW),
        (39.99, VerdictValue.ALLOW),
        (40.0, VerdictValue.WARN),
        (69.99, VerdictValue.WARN),
        (70.0, VerdictValue.BLOCK),
        (100.0, VerdictValue.BLOCK),
    ],
)
def test_verdict_follows_thresholds_at_boundaries(score: float, expected: VerdictValue):
    ## Verdict for a single layer with the given score.
    verdict = WeightsJudge()([_ok("layer_a", score)], _clock)

    assert verdict is not None
    assert verdict.verdict is expected


#### Checks that missing_layers lists enabled layers without "ok" and leaves out disabled
#### ones, in layer order.
#### Needs no parameters.
#### Gives one result of every kind.
#### Returns nothing.
def test_missing_layers_follow_contract_rule():
    ## Verdict for results of every kind.
    verdict = WeightsJudge()(
        [
            _without_score("late", Status.TIMEOUT),
            _ok("scored", 10.0),
            _without_score("off", Status.SKIPPED, SkipReason.DISABLED),
            _without_score("content", Status.SKIPPED, SkipReason.DEPENDENCY_FAILED),
            _without_score("broken", Status.ERROR, source=ResultSource.LAYER),
        ],
        _clock,
    )

    assert verdict is not None
    assert verdict.missing_layers == ["late", "content", "broken"]


#### Checks every field of the verdict and that it passes contract validation.
#### Needs no parameters.
#### Judges a scored layer with a reason and a disabled layer, then validates the verdict
#### from its JSON form.
#### Returns nothing.
def test_verdict_fields_and_contract_validation():
    ## Reason reported by the scored layer.
    reason = Reason(code="layer_a.hit", effect=Effect.RAISES, text="Rule matched")

    ## Verdict for the two results.
    verdict = WeightsJudge()(
        [
            _ok("layer_a", 55.0, [reason]),
            _without_score("off", Status.SKIPPED, SkipReason.DISABLED),
        ],
        _clock,
    )

    assert verdict is not None
    assert str(verdict.scan_id) == SCAN_ID
    assert verdict.source is VerdictSource.LAYERS
    assert verdict.verdict is VerdictValue.WARN
    assert verdict.risk == 55.0
    assert verdict.judge is not None
    assert verdict.judge.id == "weights"
    assert verdict.judge.version == "0.1.0"
    assert verdict.judge.input_mode is JudgeInputMode.T1
    assert [(s.layer_id, s.state, s.skip_reason, s.score) for s in verdict.layers] == [
        ("layer_a", Status.OK, None, 55.0),
        ("off", Status.SKIPPED, SkipReason.DISABLED, None),
    ]
    assert verdict.layers[0].reasons == [reason]
    assert all(s.score_calibrated is None for s in verdict.layers)
    assert verdict.missing_layers == []
    assert verdict.navigation is None
    assert verdict.subscan is None
    assert verdict.decided_at == DECIDED_AT
    assert Verdict.model_validate_json(verdict.model_dump_json()) == verdict


#### Checks that thresholds out of range or in the wrong order are rejected.
#### Needs warn_from and block_from: the thresholds to try.
#### Returns nothing.
@pytest.mark.parametrize(
    ("warn_from", "block_from"),
    [(0.0, 70.0), (70.0, 70.0), (80.0, 70.0), (40.0, 100.5), (-1.0, 50.0)],
)
def test_thresholds_reject_bad_values(warn_from: float, block_from: float):
    ### The rule 0 < warn < block <= 100 is broken: expect an error.
    with pytest.raises(ValueError, match="thresholds must satisfy"):
        Thresholds(warn_from=warn_from, block_from=block_from)


#### Checks that zero or negative weights are rejected.
#### Needs weights: layer weights; default_weight: weight of unlisted layers.
#### Returns nothing.
@pytest.mark.parametrize(
    ("weights", "default_weight"),
    [({"layer_a": 0.0}, 1.0), ({"layer_a": -2.0}, 1.0), ({}, 0.0)],
)
def test_weights_judge_rejects_non_positive_weights(
    weights: dict[str, float], default_weight: float
):
    ### A weight is not positive: expect an error.
    with pytest.raises(ValueError, match="must be greater than 0"):
        WeightsJudge(weights=weights, default_weight=default_weight)


#### Checks that the repository weights file loads with the default thresholds.
#### Needs no parameters.
#### Loads the judge from weights.yaml next to the module.
#### Returns nothing.
def test_load_weights_judge_reads_repo_file():
    ## Judge built from the repository file.
    judge = load_weights_judge()

    assert WEIGHTS_PATH.is_file()
    assert judge.default_weight == 1.0
    assert judge.weights["url_lexical"] == 1.0
    assert judge.weights["url_brand"] == 1.0
    assert judge.thresholds == Thresholds(warn_from=40.0, block_from=70.0)


#### Checks that the thresholds are read from the environment.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets 30 and 60 and checks the verdict at 30.
#### Returns nothing.
def test_load_weights_judge_reads_thresholds_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JUDGE_WARN_FROM", "30")
    monkeypatch.setenv("JUDGE_BLOCK_FROM", "60")

    ## Judge with thresholds from the environment.
    judge = load_weights_judge()

    assert judge.thresholds == Thresholds(warn_from=30.0, block_from=60.0)
    ## Verdict at the new warning threshold.
    verdict = judge([_ok("layer_a", 30.0)], _clock)
    assert verdict is not None
    assert verdict.verdict is VerdictValue.WARN


#### Checks that bad threshold variables give readable errors.
#### Needs monkeypatch: pytest's environment patcher; warn and block: values of the two
#### variables; message: part of the expected error.
#### Returns nothing.
@pytest.mark.parametrize(
    ("warn", "block", "message"),
    [
        ("forty", "70", "JUDGE_WARN_FROM must be a number"),
        ("80", "70", "thresholds must satisfy"),
    ],
)
def test_load_weights_judge_rejects_bad_thresholds(
    monkeypatch: pytest.MonkeyPatch, warn: str, block: str, message: str
):
    monkeypatch.setenv("JUDGE_WARN_FROM", warn)
    monkeypatch.setenv("JUDGE_BLOCK_FROM", block)

    ### A threshold is wrong: expect an error.
    with pytest.raises(ValueError, match=message):
        load_weights_judge()


#### Checks that a weights file with a wrong layout gives a readable error.
#### Needs tmp_path: pytest's temporary folder; content: YAML text of the broken file;
#### message: part of the expected error.
#### Returns nothing.
@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("- url_lexical\n", "expected a mapping"),
        ("weights: {}\n", "expected a mapping"),
        ("default_weight: high\nweights: {}\n", "'default_weight' must be a number"),
        ("default_weight: 1.0\nweights: [1]\n", "'weights' must map"),
        ("default_weight: 1.0\nweights:\n  url_lexical: yes\n", "'weights' must map"),
        ("default_weight: 1.0\nweights:\n  url_lexical: 0\n", "must be greater than 0"),
    ],
)
def test_load_weights_judge_rejects_bad_file(tmp_path: Path, content: str, message: str):
    ## Location of the broken file.
    path = tmp_path / "weights.yaml"
    path.write_text(content, encoding="utf-8")

    ### The file is wrong: expect an error.
    with pytest.raises(ValueError, match=message):
        load_weights_judge(path)
