import json
from typing import Any

import pytest
from pydantic import ValidationError
from strata_def_contracts import JudgeInfo, LayerSummary, Subscan, Verdict, VerdictValue


#### Checks that the verdict example passes validation.
#### Needs verdict_example: example dict fixture.
#### Validates the dict and compares a few fields.
#### Returns nothing.
def test_verdict_example_valid(verdict_example: dict[str, Any]):
    ## Validated verdict.
    verdict = Verdict.model_validate(verdict_example)

    assert verdict.verdict is VerdictValue.BLOCK
    assert verdict.layers[1].score is None
    assert verdict.navigation is not None
    assert verdict.navigation.final_registrable_domain == "paypa1-verify.com"


#### Checks that a verdict with a sub-scan summary is accepted.
#### Needs verdict_example: example dict fixture; other_scan_id: id of the sub-scan.
#### Adds a sub-scan with one layer and validates.
#### Returns nothing.
def test_verdict_accepts_subscan(verdict_example: dict[str, Any], other_scan_id: str):
    ## Sub-scan summary of the final address.
    subscan = {
        "scan_id": other_scan_id,
        "url_redacted": "https://paypa1-verify.com/signin",
        "layers": [{"layer_id": "url_brand", "state": "ok", "score": 90.0}],
    }

    ## Validated verdict with the sub-scan.
    verdict = Verdict.model_validate({**verdict_example, "subscan": subscan})

    assert isinstance(verdict.subscan, Subscan)


#### Checks that a sub-scan id other than UUID version 7 is rejected.
#### Needs no parameters.
#### Validates a Subscan with a version 4 UUID and expects a ValidationError.
#### Returns nothing.
def test_subscan_rejects_non_v7_uuid():
    with pytest.raises(ValidationError):
        Subscan.model_validate(
            {
                "scan_id": "8f14e45f-ceea-467f-a0e6-5b1f4c3d2a10",
                "url_redacted": "https://a.com/",
                "layers": [],
            }
        )


#### Checks that a judge version outside SemVer is rejected.
#### Needs no parameters.
#### Validates a JudgeInfo with version "1.2" and expects a ValidationError.
#### Returns nothing.
def test_judge_info_rejects_bad_version():
    with pytest.raises(ValidationError):
        JudgeInfo.model_validate({"id": "meta_model", "version": "1.2", "input_mode": "T2"})


#### Checks that a layer summary with a score but without the ok state is rejected.
#### Needs field: score or score_calibrated.
#### Validates a timed-out summary with that score set and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["score", "score_calibrated"])
def test_layer_summary_rejects_score_without_ok_state(field: str):
    with pytest.raises(ValidationError, match="state"):
        LayerSummary.model_validate({"layer_id": "content_dl", "state": "timeout", field: 50.0})


#### Checks that layer summary scores outside 0-100 are rejected.
#### Needs field: score or score_calibrated.
#### Validates a successful summary with 101 in that field and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["score", "score_calibrated"])
def test_layer_summary_rejects_score_out_of_range(field: str):
    with pytest.raises(ValidationError):
        LayerSummary.model_validate({"layer_id": "url_brand", "state": "ok", field: 101.0})


#### Checks that a skip reason without the skipped state is rejected.
#### Needs no parameters.
#### Validates a timed-out summary with skip_reason set and expects a ValidationError.
#### Returns nothing.
def test_layer_summary_rejects_skip_reason_without_skipped_state():
    with pytest.raises(ValidationError, match="skip_reason"):
        LayerSummary.model_validate(
            {"layer_id": "content_dl", "state": "timeout", "skip_reason": "disabled"}
        )


#### Checks that the skipped state without a skip reason is rejected.
#### Needs no parameters.
#### Validates a skipped summary with no skip_reason and expects a ValidationError.
#### Returns nothing.
def test_layer_summary_rejects_skipped_state_without_skip_reason():
    with pytest.raises(ValidationError, match="skip_reason"):
        LayerSummary.model_validate({"layer_id": "content_dl", "state": "skipped"})


#### Checks that a layer disabled for the scan is not counted as missing.
#### Needs verdict_example: example dict fixture.
#### Adds a skipped/disabled layer to the example, leaves missing_layers unchanged and
#### validates.
#### Returns nothing.
def test_verdict_disabled_layer_not_in_missing_layers(verdict_example: dict[str, Any]):
    ## Summary of a layer disabled for this scan.
    disabled = {"layer_id": "url_blocklist", "state": "skipped", "skip_reason": "disabled"}

    ## Validated verdict with the disabled layer.
    verdict = Verdict.model_validate(
        {**verdict_example, "layers": [*verdict_example["layers"], disabled]}
    )

    assert verdict.missing_layers == ["content_dl"]


#### Checks that listing a disabled layer in missing_layers is rejected.
#### Needs verdict_example: example dict fixture.
#### Adds a skipped/disabled layer and also puts its id into missing_layers.
#### Returns nothing.
def test_verdict_rejects_disabled_layer_in_missing_layers(verdict_example: dict[str, Any]):
    ## Summary of a layer disabled for this scan.
    disabled = {"layer_id": "url_blocklist", "state": "skipped", "skip_reason": "disabled"}

    with pytest.raises(ValidationError, match="missing_layers"):
        Verdict.model_validate(
            {
                **verdict_example,
                "layers": [*verdict_example["layers"], disabled],
                "missing_layers": ["content_dl", "url_blocklist"],
            }
        )


#### Checks that skipped layers other than disabled ones are counted as missing.
#### Needs verdict_example: example dict fixture; skip_reason: a skip reason that is a
#### real gap in the scan.
#### Adds a skipped layer with that reason, validates with its id in missing_layers, then
#### without it and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("skip_reason", ["not_applicable", "dependency_failed"])
def test_verdict_skipped_layer_in_missing_layers(verdict_example: dict[str, Any], skip_reason: str):
    ## Verdict with the skipped layer listed as missing.
    payload = {
        **verdict_example,
        "layers": [
            *verdict_example["layers"],
            {"layer_id": "content_brand", "state": "skipped", "skip_reason": skip_reason},
        ],
        "missing_layers": ["content_dl", "content_brand"],
    }
    assert Verdict.model_validate(payload).missing_layers == ["content_dl", "content_brand"]

    with pytest.raises(ValidationError, match="missing_layers"):
        Verdict.model_validate({**payload, "missing_layers": ["content_dl"]})


#### Checks that a risk outside 0-100 is rejected.
#### Needs verdict_example: example dict fixture; risk: an out-of-range risk.
#### Replaces the risk and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("risk", [-1.0, 100.5])
def test_verdict_rejects_risk_out_of_range(verdict_example: dict[str, Any], risk: float):
    with pytest.raises(ValidationError):
        Verdict.model_validate({**verdict_example, "risk": risk})


#### Checks that a verdict from layers requires the judge and the risk.
#### Needs verdict_example: example dict fixture; field: judge or risk.
#### Sets that field to None and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["judge", "risk"])
def test_verdict_from_layers_requires_judge_and_risk(verdict_example: dict[str, Any], field: str):
    with pytest.raises(ValidationError, match="layers"):
        Verdict.model_validate({**verdict_example, field: None})


#### Checks that an allowlist verdict without judge, risk and layers is accepted.
#### Needs verdict_example: example dict fixture.
#### Builds an ALLOW verdict from the allowlist and validates.
#### Returns nothing.
def test_verdict_accepts_allowlist(verdict_example: dict[str, Any]):
    ## Validated allowlist verdict.
    verdict = Verdict.model_validate(
        {
            **verdict_example,
            "source": "allowlist",
            "verdict": "ALLOW",
            "risk": None,
            "judge": None,
            "layers": [],
            "missing_layers": [],
            "navigation": None,
        }
    )

    assert verdict.risk is None


#### Checks that an allowlist verdict with a judge, a risk or layers is rejected.
#### Needs verdict_example: example dict fixture; overrides: one forbidden field filled in.
#### Builds an allowlist verdict with that field and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize(
    "overrides",
    [
        {"judge": {"id": "meta_model", "version": "1.2.0", "input_mode": "T2"}},
        {"risk": 5.0},
        {"layers": [{"layer_id": "url_brand", "state": "ok", "score": 3.0}]},
    ],
)
def test_verdict_rejects_allowlist_with_judge_risk_or_layers(
    verdict_example: dict[str, Any], overrides: dict[str, Any]
):
    ## Allowlist verdict with nothing filled in, valid on its own.
    allowlist = {
        **verdict_example,
        "source": "allowlist",
        "verdict": "ALLOW",
        "risk": None,
        "judge": None,
        "layers": [],
        "missing_layers": [],
    }

    with pytest.raises(ValidationError, match="allowlist"):
        Verdict.model_validate({**allowlist, **overrides})


#### Checks that a cached verdict carries the risk.
#### Needs verdict_example: example dict fixture.
#### Validates a cached verdict with risk, then without it and expects a ValidationError.
#### Returns nothing.
def test_verdict_from_cache_requires_risk(verdict_example: dict[str, Any]):
    ## Cached verdict with the original risk.
    cached = {**verdict_example, "source": "cache"}
    Verdict.model_validate(cached)

    with pytest.raises(ValidationError, match="cache"):
        Verdict.model_validate({**cached, "risk": None})


#### Checks that missing_layers must list exactly the layers whose state is not ok.
#### Needs verdict_example: example dict fixture; missing: a wrong missing_layers list.
#### Replaces missing_layers and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize(
    "missing",
    [[], ["url_brand"], ["content_dl", "url_brand"], ["content_dl", "content_dl"]],
)
def test_verdict_rejects_wrong_missing_layers(verdict_example: dict[str, Any], missing: list[str]):
    with pytest.raises(ValidationError, match="missing_layers"):
        Verdict.model_validate({**verdict_example, "missing_layers": missing})


#### Checks that a decision time without a time zone is rejected.
#### Needs verdict_example: example dict fixture.
#### Removes the "Z" suffix from decided_at and expects a ValidationError.
#### Returns nothing.
def test_verdict_rejects_naive_decided_at(verdict_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        Verdict.model_validate(
            {**verdict_example, "decided_at": verdict_example["decided_at"].removesuffix("Z")}
        )


#### Checks that creating a verdict with an unknown field fails, also in a nested model.
#### Needs verdict_example: example dict fixture.
#### Adds an extra field at the top level and inside navigation and expects ValidationError.
#### Returns nothing.
def test_verdict_rejects_unknown_field(verdict_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        Verdict.model_validate({**verdict_example, "confidence": 0.9})
    ## Navigation with an extra field.
    navigation = {**verdict_example["navigation"], "hops": 2}
    with pytest.raises(ValidationError):
        Verdict.model_validate({**verdict_example, "navigation": navigation})


#### Checks that reading a verdict message ignores unknown fields at every level.
#### Needs verdict_example: example dict fixture.
#### Adds extra fields at the top level, in the judge, in a layer summary and in
#### navigation, reads the JSON with extra="ignore" and compares with the clean verdict.
#### Returns nothing.
def test_verdict_read_ignores_unknown_fields(verdict_example: dict[str, Any]):
    ## Verdict with fields from a newer sender at several levels.
    noisy = {
        **verdict_example,
        "confidence": 0.9,
        "judge": {**verdict_example["judge"], "threshold": 70},
        "layers": [
            {**verdict_example["layers"][0], "weight": 0.4},
            verdict_example["layers"][1],
        ],
        "navigation": {**verdict_example["navigation"], "hops": 2},
    }

    assert Verdict.model_validate_json(json.dumps(noisy), extra="ignore") == (
        Verdict.model_validate(verdict_example)
    )


#### Checks that serializing and reading back gives the same verdict.
#### Needs verdict_example: example dict fixture.
#### Dumps the validated verdict to JSON and validates it again.
#### Returns nothing.
def test_verdict_json_round_trip(verdict_example: dict[str, Any]):
    ## Validated verdict.
    verdict = Verdict.model_validate(verdict_example)

    assert Verdict.model_validate_json(verdict.model_dump_json()) == verdict
