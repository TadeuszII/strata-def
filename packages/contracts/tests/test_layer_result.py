import json
from typing import Any

import pytest
from pydantic import ValidationError
from strata_def_contracts import (
    MAX_FEATURE_TEXT,
    MAX_FEATURES,
    MAX_REASONS,
    LayerResult,
    Reason,
    Status,
)


#### Builds a result without a score from the layer result example.
#### Needs example: layer result example dict; overrides: fields to set on top of it.
#### Removes the score, reasons and features of the successful example, then applies the
#### overrides.
#### Returns a new dict.
def _without_score(example: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    return {**example, "score": None, "reasons": [], "features": {}, **overrides}


#### Checks that the layer result example passes validation.
#### Needs layer_result_example: example dict fixture.
#### Validates the dict and compares a few fields.
#### Returns nothing.
def test_layer_result_example_valid(layer_result_example: dict[str, Any]):
    ## Validated layer result.
    result = LayerResult.model_validate(layer_result_example)

    assert result.status is Status.OK
    assert result.score == 85.0
    assert result.reasons[0].params["distance"] == 1
    assert result.features["homoglyph_match"] is False


#### Checks that a collector result with status ok and no score is accepted.
#### Needs layer_result_example: example dict fixture.
#### Builds a Scraper result with final_url and produced.snapshot_id and validates it.
#### Returns nothing.
def test_layer_result_accepts_collector_ok_without_score(layer_result_example: dict[str, Any]):
    ## Validated Scraper result.
    result = LayerResult.model_validate(
        _without_score(
            layer_result_example,
            layer_id="content_scraper",
            final_url="https://paypa1.co.uk/login?session=abc",
            produced={"snapshot_id": "snap-001"},
        )
    )

    assert result.score is None
    assert result.produced == {"snapshot_id": "snap-001"}


#### Checks that a score with any status other than ok is rejected.
#### Needs layer_result_example: example dict fixture; overrides: a consistent non-ok
#### outcome from the parametrize list.
#### Adds score 50 to that outcome and expects a ValidationError about the score.
#### Returns nothing.
@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "error", "error": "boom"},
        {"status": "timeout", "source": "aggregator"},
        {"status": "skipped", "skip_reason": "not_applicable"},
    ],
)
def test_layer_result_rejects_score_without_ok_status(
    layer_result_example: dict[str, Any], overrides: dict[str, Any]
):
    ## Outcome without a score, valid on its own.
    payload = _without_score(layer_result_example, **overrides)
    LayerResult.model_validate(payload)

    with pytest.raises(ValidationError, match="score"):
        LayerResult.model_validate({**payload, "score": 50.0})


#### Checks that a score outside 0-100 is rejected.
#### Needs layer_result_example: example dict fixture; score: an out-of-range score.
#### Replaces the score and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("score", [-0.1, 100.1, 250])
def test_layer_result_rejects_score_out_of_range(
    layer_result_example: dict[str, Any], score: float
):
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "score": score})


#### Checks that a skip reason without the skipped status is rejected.
#### Needs layer_result_example: example dict fixture.
#### Sets skip_reason on a successful result and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_skip_reason_without_skipped(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="skip_reason"):
        LayerResult.model_validate({**layer_result_example, "skip_reason": "not_applicable"})


#### Checks that the skipped status without a skip reason is rejected.
#### Needs layer_result_example: example dict fixture.
#### Sets status skipped and leaves skip_reason empty.
#### Returns nothing.
def test_layer_result_rejects_skipped_without_skip_reason(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="skip_reason"):
        LayerResult.model_validate(_without_score(layer_result_example, status="skipped"))


#### Checks that a timeout written by the aggregator is accepted.
#### Needs layer_result_example: example dict fixture.
#### Builds a timeout result with source aggregator and validates.
#### Returns nothing.
def test_layer_result_accepts_timeout_from_aggregator(layer_result_example: dict[str, Any]):
    ## Validated timeout result.
    result = LayerResult.model_validate(
        _without_score(layer_result_example, status="timeout", source="aggregator")
    )

    assert result.status is Status.TIMEOUT


#### Checks that a timeout written by the layer is rejected.
#### Needs layer_result_example: example dict fixture.
#### Builds a timeout result with source layer and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_timeout_from_layer(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="aggregator"):
        LayerResult.model_validate(
            _without_score(layer_result_example, status="timeout", source="layer")
        )


#### Checks that each skip reason is accepted from its proper writer.
#### Needs layer_result_example: example dict fixture; skip_reason and source: a skip
#### reason with the source that must write it.
#### Builds the skipped result and validates.
#### Returns nothing.
@pytest.mark.parametrize(
    ("skip_reason", "source"),
    [
        ("disabled", "aggregator"),
        ("dependency_failed", "aggregator"),
        ("deadline_passed", "layer"),
        ("not_applicable", "layer"),
    ],
)
def test_layer_result_accepts_skip_from_proper_source(
    layer_result_example: dict[str, Any], skip_reason: str, source: str
):
    ## Validated skipped result.
    result = LayerResult.model_validate(
        _without_score(
            layer_result_example, status="skipped", skip_reason=skip_reason, source=source
        )
    )

    assert result.skip_reason == skip_reason


#### Checks that each skip reason is rejected from the wrong writer.
#### Needs layer_result_example: example dict fixture; skip_reason and source: a skip
#### reason with the source that must not write it.
#### Builds the skipped result and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize(
    ("skip_reason", "source"),
    [
        ("disabled", "layer"),
        ("dependency_failed", "layer"),
        ("deadline_passed", "aggregator"),
        ("not_applicable", "aggregator"),
    ],
)
def test_layer_result_rejects_skip_from_wrong_source(
    layer_result_example: dict[str, Any], skip_reason: str, source: str
):
    with pytest.raises(ValidationError, match="source"):
        LayerResult.model_validate(
            _without_score(
                layer_result_example, status="skipped", skip_reason=skip_reason, source=source
            )
        )


#### Checks that error details with the error status are accepted.
#### Needs layer_result_example: example dict fixture.
#### Builds an error result with details and validates.
#### Returns nothing.
def test_layer_result_accepts_error_details_with_error_status(
    layer_result_example: dict[str, Any],
):
    ## Validated error result.
    result = LayerResult.model_validate(
        _without_score(layer_result_example, status="error", error="DNS resolver unreachable")
    )

    assert result.error == "DNS resolver unreachable"


#### Checks that error details with a status other than error are rejected.
#### Needs layer_result_example: example dict fixture.
#### Adds error details to the successful example and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_error_details_without_error_status(
    layer_result_example: dict[str, Any],
):
    with pytest.raises(ValidationError, match="error"):
        LayerResult.model_validate({**layer_result_example, "error": "boom"})


#### Checks that a reason belonging to another layer is rejected.
#### Needs layer_result_example: example dict fixture.
#### Renames the reason code to another layer's prefix and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_reason_of_other_layer(layer_result_example: dict[str, Any]):
    ## Reason with the prefix of a different layer.
    reason = {**layer_result_example["reasons"][0], "code": "url_lexical.typosquat"}

    with pytest.raises(ValidationError, match="url_brand"):
        LayerResult.model_validate({**layer_result_example, "reasons": [reason]})


#### Checks that a reason code without the "<layer_id>.<name>" form is rejected.
#### Needs code: a malformed reason code.
#### Validates a Reason with that code and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("code", ["typosquat", "url_brand.", "URL_BRAND.typosquat", "a.b.c"])
def test_reason_rejects_malformed_code(code: str):
    with pytest.raises(ValidationError):
        Reason.model_validate({"code": code, "effect": "raises", "params": {}, "text": "x"})


#### Checks that reason params accept only flat values.
#### Needs no parameters.
#### Validates a Reason with a list in params and expects a ValidationError.
#### Returns nothing.
def test_reason_rejects_nested_params():
    with pytest.raises(ValidationError):
        Reason.model_validate(
            {"code": "url_brand.x", "effect": "lowers", "params": {"b": [1]}, "text": "x"}
        )


#### Checks that at most MAX_REASONS reasons are accepted.
#### Needs layer_result_example: example dict fixture.
#### Validates MAX_REASONS copies of the reason, then one more and expects a ValidationError.
#### Returns nothing.
def test_layer_result_limits_reason_count(layer_result_example: dict[str, Any]):
    ## Example reason repeated as needed.
    reason = layer_result_example["reasons"][0]
    LayerResult.model_validate({**layer_result_example, "reasons": [reason] * MAX_REASONS})

    with pytest.raises(ValidationError):
        LayerResult.model_validate(
            {**layer_result_example, "reasons": [reason] * (MAX_REASONS + 1)}
        )


#### Checks that at most MAX_FEATURES features are accepted.
#### Needs layer_result_example: example dict fixture.
#### Validates MAX_FEATURES features, then one more and expects a ValidationError.
#### Returns nothing.
def test_layer_result_limits_feature_count(layer_result_example: dict[str, Any]):
    ## MAX_FEATURES numeric features with distinct names.
    features = {f"f{i}": i for i in range(MAX_FEATURES)}
    LayerResult.model_validate({**layer_result_example, "features": features})

    with pytest.raises(ValidationError):
        LayerResult.model_validate(
            {**layer_result_example, "features": {**features, "one_more": 1}}
        )


#### Checks that a feature text longer than MAX_FEATURE_TEXT is rejected.
#### Needs layer_result_example: example dict fixture.
#### Validates a text of exactly MAX_FEATURE_TEXT characters, then one character longer.
#### Returns nothing.
def test_layer_result_limits_feature_text(layer_result_example: dict[str, Any]):
    LayerResult.model_validate(
        {**layer_result_example, "features": {"title": "x" * MAX_FEATURE_TEXT}}
    )

    with pytest.raises(ValidationError):
        LayerResult.model_validate(
            {**layer_result_example, "features": {"title": "x" * (MAX_FEATURE_TEXT + 1)}}
        )


#### Checks that features accept only flat values.
#### Needs layer_result_example: example dict fixture; value: a list, dict or None.
#### Puts the value into features and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("value", [[0.1, 0.2], {"a": 1}, None])
def test_layer_result_rejects_nested_feature(layer_result_example: dict[str, Any], value: Any):
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "features": {"vector": value}})


#### Checks that a layer version outside SemVer is rejected.
#### Needs layer_result_example: example dict fixture; version: a malformed version.
#### Replaces layer_version and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("version", ["2.0", "v2.0.0", "2.0.0-beta", "02.0.0"])
def test_layer_result_rejects_bad_layer_version(layer_result_example: dict[str, Any], version: str):
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "layer_version": version})


#### Checks that a finish time earlier than the start time is rejected.
#### Needs layer_result_example: example dict fixture.
#### Moves finished_at before started_at and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_finish_before_start(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="finished_at"):
        LayerResult.model_validate(
            {**layer_result_example, "finished_at": "2026-11-07T14:40:00.000Z"}
        )


#### Checks that equal start and finish times are accepted.
#### Needs layer_result_example: example dict fixture.
#### Sets finished_at equal to started_at with zero latency and validates.
#### Returns nothing.
def test_layer_result_accepts_equal_start_and_finish(layer_result_example: dict[str, Any]):
    ## Validated instant result.
    result = LayerResult.model_validate(
        {
            **layer_result_example,
            "finished_at": layer_result_example["started_at"],
            "latency_ms": 0,
        }
    )

    assert result.finished_at == result.started_at


#### Checks that a negative latency is rejected.
#### Needs layer_result_example: example dict fixture.
#### Sets latency_ms to -1 and expects a ValidationError.
#### Returns nothing.
def test_layer_result_rejects_negative_latency(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "latency_ms": -1})


#### Checks that dates without a time zone are rejected.
#### Needs layer_result_example: example dict fixture; field: the date field to break.
#### Removes the "Z" suffix from the date and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["started_at", "finished_at"])
def test_layer_result_rejects_naive_datetime(layer_result_example: dict[str, Any], field: str):
    ## Same moment written without a time zone.
    naive = layer_result_example[field].removesuffix("Z")

    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, field: naive})


#### Checks that creating a result with an unknown field fails, also inside a reason.
#### Needs layer_result_example: example dict fixture.
#### Adds an extra field at the top level and inside the reason and expects ValidationError.
#### Returns nothing.
def test_layer_result_rejects_unknown_field(layer_result_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "scroe": 85.0})
    ## Reason with an extra field.
    reason = {**layer_result_example["reasons"][0], "weight": 2}
    with pytest.raises(ValidationError):
        LayerResult.model_validate({**layer_result_example, "reasons": [reason]})


#### Checks that reading a result message ignores unknown fields, also inside reasons.
#### Needs layer_result_example: example dict fixture.
#### Adds extra fields at the top level and inside the reason, reads the JSON with
#### extra="ignore" and compares with the clean result.
#### Returns nothing.
def test_layer_result_read_ignores_unknown_fields(layer_result_example: dict[str, Any]):
    ## Reason with a field from a newer sender.
    reason = {**layer_result_example["reasons"][0], "weight": 2}
    ## Result with fields from a newer sender at two levels.
    noisy = {**layer_result_example, "gpu": "none", "reasons": [reason]}

    assert LayerResult.model_validate_json(json.dumps(noisy), extra="ignore") == (
        LayerResult.model_validate(layer_result_example)
    )


#### Checks that serializing and reading back gives the same result.
#### Needs layer_result_example: example dict fixture.
#### Dumps the validated result to JSON and validates it again.
#### Returns nothing.
def test_layer_result_json_round_trip(layer_result_example: dict[str, Any]):
    ## Validated layer result.
    result = LayerResult.model_validate(layer_result_example)

    assert LayerResult.model_validate_json(result.model_dump_json()) == result
