import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from strata_def_contracts import (
    JudgeInfo,
    JudgeInputMode,
    LayerResult,
    LayerSummary,
    SkipReason,
    Status,
    Verdict,
    VerdictSource,
    VerdictValue,
)
from strata_def_core.layer_runtime import Clock

## Location of the file with the layer weights, next to this module.
WEIGHTS_PATH = Path(__file__).resolve().parent / "weights.yaml"

## Environment variable with the risk from which the verdict is WARN.
WARN_FROM_ENV = "JUDGE_WARN_FROM"

## Environment variable with the risk from which the verdict is BLOCK.
BLOCK_FROM_ENV = "JUDGE_BLOCK_FROM"

## Default risk from which the verdict is WARN; temporary, until thresholds are set on data.
DEFAULT_WARN_FROM = 40.0

## Default risk from which the verdict is BLOCK; temporary, until thresholds are set on data.
DEFAULT_BLOCK_FROM = 70.0

## Identity of this judge written into every verdict; it reads raw scores (input mode T1).
JUDGE_INFO = JudgeInfo(id="weights", version="0.1.0", input_mode=JudgeInputMode.T1)


##### Risk thresholds of the verdict: below warn_from ALLOW, below block_from WARN, otherwise
##### BLOCK. The rule 0 < warn_from < block_from <= 100 is checked on creation.
@dataclass(frozen=True)
class Thresholds:
    ## Risk 0-100 from which the verdict is WARN.
    warn_from: float = DEFAULT_WARN_FROM
    ## Risk 0-100 from which the verdict is BLOCK.
    block_from: float = DEFAULT_BLOCK_FROM

    #### Checks the order and range of the thresholds when they are created.
    #### Needs warn_from and block_from.
    #### Requires 0 < warn_from < block_from <= 100.
    #### Raises ValueError naming the variables when the rule is broken.
    #### Returns nothing.
    def __post_init__(self) -> None:
        ### The thresholds are out of range or in the wrong order: reject.
        if not 0 < self.warn_from < self.block_from <= 100:
            raise ValueError(
                f"thresholds must satisfy 0 < {WARN_FROM_ENV} < {BLOCK_FROM_ENV} <= 100, "
                f"got {WARN_FROM_ENV}={self.warn_from}, {BLOCK_FROM_ENV}={self.block_from}"
            )

    #### Maps a risk to a verdict value.
    #### Needs risk: risk 0-100.
    #### Compares the risk with warn_from, then with block_from.
    #### Returns ALLOW, WARN or BLOCK.
    def verdict_for(self, risk: float) -> VerdictValue:
        ### The risk is below the warning threshold.
        if risk < self.warn_from:
            return VerdictValue.ALLOW
        ### The risk is at least the warning threshold but below the blocking one.
        elif risk < self.block_from:
            return VerdictValue.WARN
        ### The risk reaches the blocking threshold.
        else:
            return VerdictValue.BLOCK


##### Judge "weights": risk is the weighted mean of the raw scores of the layers that gave a
##### score, with their weights rescaled to add up to 1; layers without a score are left out,
##### never counted as 0. Called as judge(results, clock).
@dataclass(frozen=True)
class WeightsJudge:
    ## Weight of each layer by layer id; every weight is greater than 0.
    weights: dict[str, float] = field(default_factory=dict)
    ## Weight of a layer without an entry in weights; greater than 0.
    default_weight: float = 1.0
    ## Risk thresholds of the verdict.
    thresholds: Thresholds = field(default_factory=Thresholds)

    #### Checks that every weight is positive when the judge is created.
    #### Needs weights and default_weight.
    #### Raises ValueError naming the first weight that is not greater than 0.
    #### Returns nothing.
    def __post_init__(self) -> None:
        ### The default weight is not positive: reject.
        if self.default_weight <= 0:
            raise ValueError(f"default_weight must be greater than 0, got {self.default_weight}")
        ### Go through the layer weights one by one.
        for layer_id, weight in self.weights.items():
            ### The weight is not positive: reject.
            if weight <= 0:
                raise ValueError(f"weight of {layer_id!r} must be greater than 0, got {weight}")

    #### Decides the verdict of one scan from its layer results.
    #### Needs results: every layer result of the scan, in layer order; clock: function
    #### returning the current aware datetime, for decided_at.
    #### Computes the weighted risk from the scored results, maps it to a verdict with the
    #### thresholds and summarizes every result.
    #### Returns the Verdict, or None when no layer gave a score (the scan failed; no risk is
    #### made up).
    def __call__(self, results: list[LayerResult], clock: Clock) -> Verdict | None:
        ## Weighted risk 0-100, or None when no layer gave a score.
        risk = self._risk(results)
        ### No layer gave a score: the judge cannot decide.
        if risk is None:
            return None
        ## Summary of each layer, in result order.
        layers = [_summary(result) for result in results]
        return Verdict(
            scan_id=results[0].scan_id,
            source=VerdictSource.LAYERS,
            verdict=self.thresholds.verdict_for(risk),
            risk=risk,
            judge=JUDGE_INFO,
            layers=layers,
            missing_layers=_missing_layers(layers),
            decided_at=clock(),
        )

    #### Computes the weighted mean of the raw scores of the layers that gave a score.
    #### Needs results: layer results of the scan.
    #### Keeps results with status "ok" and a score, takes each layer's weight (or the default)
    #### and divides the weighted sum by the sum of the weights used, which is the same as
    #### rescaling those weights to add up to 1.
    #### Returns the risk 0-100, or None when no result has a score.
    def _risk(self, results: list[LayerResult]) -> float | None:
        ## Results with a usable score.
        scored = [r for r in results if r.status is Status.OK and r.score is not None]
        ### No layer gave a score: there is no risk to compute.
        if not scored:
            return None
        ## Weight of each scored result, in the order of scored.
        weights = [self.weights.get(r.layer_id, self.default_weight) for r in scored]
        ## Weighted sum of the scores.
        weighted_sum = sum(w * r.score for w, r in zip(weights, scored, strict=True))
        return weighted_sum / sum(weights)


#### Builds the weights judge from the weights file and the threshold variables.
#### Needs path: location of the weights file, WEIGHTS_PATH by default; the environment
#### variables JUDGE_WARN_FROM and JUDGE_BLOCK_FROM (missing or empty means the default).
#### Reads the file and the thresholds once; the judge then keeps them.
#### Raises ValueError when the file or a variable is wrong.
#### Returns the WeightsJudge.
def load_weights_judge(path: Path = WEIGHTS_PATH) -> WeightsJudge:
    ## Raw content of the weights file as Python data.
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    _check_weights_layout(data, path)
    return WeightsJudge(
        weights={layer_id: float(weight) for layer_id, weight in data["weights"].items()},
        default_weight=float(data["default_weight"]),
        thresholds=Thresholds(
            warn_from=_read_threshold(WARN_FROM_ENV, DEFAULT_WARN_FROM),
            block_from=_read_threshold(BLOCK_FROM_ENV, DEFAULT_BLOCK_FROM),
        ),
    )


#### Checks the layout of the parsed weights file.
#### Needs data: parsed content of the file; path: its location, for error messages.
#### Requires a mapping with exactly the keys default_weight and weights, a number as
#### default_weight and a mapping of layer ids to numbers as weights; the values themselves
#### are checked by WeightsJudge.
#### Raises ValueError at the first broken rule.
#### Returns nothing.
def _check_weights_layout(data: object, path: Path) -> None:
    ### The top level is not a mapping with the two expected keys: reject.
    if not isinstance(data, dict) or set(data) != {"default_weight", "weights"}:
        raise ValueError(f"{path}: expected a mapping with keys 'default_weight' and 'weights'")
    ### The default weight is not a number: reject.
    if not _is_number(data["default_weight"]):
        raise ValueError(f"{path}: 'default_weight' must be a number")
    ## Layer weights as written in the file.
    weights = data["weights"]
    ### The weights are not a mapping of layer ids to numbers: reject.
    if not isinstance(weights, dict) or not all(
        isinstance(k, str) and _is_number(v) for k, v in weights.items()
    ):
        raise ValueError(f"{path}: 'weights' must map layer ids to numbers")


#### Tells whether a parsed YAML value is a number.
#### Needs value: the parsed value.
#### Accepts int and float but not bool (which is an int subclass in Python).
#### Returns True for a number.
def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


#### Reads one risk threshold from the environment.
#### Needs name: the environment variable; default: threshold used when it is missing or empty.
#### Parses the text as a float; text that is not a number raises ValueError with the name.
#### Returns the threshold.
def _read_threshold(name: str, default: float) -> float:
    ## Text of the variable with surrounding spaces removed, "" when it is not set.
    text = os.environ.get(name, "").strip()
    ### The variable is missing or empty: use the default.
    if not text:
        return default
    ### Parse the text as a number.
    try:
        return float(text)
    ### The text is not a number: report the variable and its value.
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {text!r}") from exc


#### Summarizes one layer result for the verdict.
#### Needs result: the layer result.
#### Copies the state, skip reason, raw score and reasons; there is no calibration yet, so
#### score_calibrated is None.
#### Returns the LayerSummary.
def _summary(result: LayerResult) -> LayerSummary:
    return LayerSummary(
        layer_id=result.layer_id,
        state=result.status,
        skip_reason=result.skip_reason,
        score=result.score,
        score_calibrated=None,
        reasons=result.reasons,
    )


#### Lists the enabled layers that gave no usable result.
#### Needs layers: summaries of all layers, in layer order.
#### Keeps layers whose state is not "ok", leaving out layers disabled for this scan, as the
#### contract requires.
#### Returns the layer ids, in layer order.
def _missing_layers(layers: list[LayerSummary]) -> list[str]:
    return [
        layer.layer_id
        for layer in layers
        if layer.state is not Status.OK and layer.skip_reason is not SkipReason.DISABLED
    ]
