import json
from typing import Any

import pytest
from pydantic import ValidationError
from strata_def_contracts import Artifacts, LayerInput, Mode, NavigationStep


#### Checks that the layer input example passes validation.
#### Needs layer_input_example: example dict fixture.
#### Validates the dict and compares a few fields.
#### Returns nothing.
def test_layer_input_example_valid(layer_input_example: dict[str, Any]):
    ## Validated layer input.
    layer_input = LayerInput.model_validate(layer_input_example)

    assert layer_input.mode is Mode.LIVE
    assert layer_input.scan_id.version == 7
    assert layer_input.artifacts is None


#### Checks that the input accepts Scraper artifacts.
#### Needs layer_input_example and artifacts_example: example dict fixtures.
#### Puts the artifacts into the input and validates.
#### Returns nothing.
def test_layer_input_accepts_artifacts(
    layer_input_example: dict[str, Any], artifacts_example: dict[str, Any]
):
    ## Validated layer input with artifacts.
    layer_input = LayerInput.model_validate({**layer_input_example, "artifacts": artifacts_example})

    assert isinstance(layer_input.artifacts, Artifacts)
    assert layer_input.artifacts.navigation_chain[0].type == "http_301"


#### Checks that a scan id other than UUID version 7 is rejected.
#### Needs layer_input_example: example dict fixture; field: an id field to break.
#### Puts a UUID version 4 into the field and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["scan_id", "parent_scan_id", "replay_of_scan_id"])
def test_layer_input_rejects_non_v7_uuid(layer_input_example: dict[str, Any], field: str):
    ## Payload with a version 4 UUID; depth and mode follow so that only the id is wrong.
    payload = {
        **layer_input_example,
        "depth": 1 if field == "parent_scan_id" else 0,
        "mode": "replay" if field == "replay_of_scan_id" else "live",
        field: "8f14e45f-ceea-467f-a0e6-5b1f4c3d2a10",
    }

    with pytest.raises(ValidationError):
        LayerInput.model_validate(payload)


#### Checks that depth outside 0-1 is rejected.
#### Needs layer_input_example: example dict fixture; other_scan_id: a parent id.
#### Sets depth 2 with a parent and expects a ValidationError.
#### Returns nothing.
def test_layer_input_rejects_depth_above_one(
    layer_input_example: dict[str, Any], other_scan_id: str
):
    with pytest.raises(ValidationError):
        LayerInput.model_validate(
            {**layer_input_example, "depth": 2, "parent_scan_id": other_scan_id}
        )


#### Checks that a sub-scan with its parent is accepted.
#### Needs layer_input_example: example dict fixture; other_scan_id: a parent id.
#### Sets depth 1 and parent_scan_id together and validates.
#### Returns nothing.
def test_layer_input_accepts_sub_scan(layer_input_example: dict[str, Any], other_scan_id: str):
    ## Validated sub-scan input.
    layer_input = LayerInput.model_validate(
        {**layer_input_example, "depth": 1, "parent_scan_id": other_scan_id}
    )

    assert layer_input.depth == 1


#### Checks that depth 1 without a parent is rejected.
#### Needs layer_input_example: example dict fixture.
#### Sets depth 1 and leaves parent_scan_id empty.
#### Returns nothing.
def test_layer_input_rejects_depth_one_without_parent(layer_input_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="parent_scan_id"):
        LayerInput.model_validate({**layer_input_example, "depth": 1})


#### Checks that a parent at depth 0 is rejected.
#### Needs layer_input_example: example dict fixture; other_scan_id: a parent id.
#### Sets parent_scan_id and leaves depth 0.
#### Returns nothing.
def test_layer_input_rejects_parent_at_depth_zero(
    layer_input_example: dict[str, Any], other_scan_id: str
):
    with pytest.raises(ValidationError, match="parent_scan_id"):
        LayerInput.model_validate({**layer_input_example, "parent_scan_id": other_scan_id})


#### Checks that a replay with the replayed scan id is accepted.
#### Needs layer_input_example: example dict fixture; other_scan_id: the replayed scan id.
#### Sets mode replay and replay_of_scan_id together and validates.
#### Returns nothing.
def test_layer_input_accepts_replay(layer_input_example: dict[str, Any], other_scan_id: str):
    ## Validated replay input.
    layer_input = LayerInput.model_validate(
        {
            **layer_input_example,
            "mode": "replay",
            "origin": "replay",
            "replay_of_scan_id": other_scan_id,
        }
    )

    assert layer_input.mode is Mode.REPLAY


#### Checks that replay mode without the replayed scan id is rejected.
#### Needs layer_input_example: example dict fixture.
#### Sets mode replay and leaves replay_of_scan_id empty.
#### Returns nothing.
def test_layer_input_rejects_replay_without_scan_id(layer_input_example: dict[str, Any]):
    with pytest.raises(ValidationError, match="replay_of_scan_id"):
        LayerInput.model_validate({**layer_input_example, "mode": "replay"})


#### Checks that a replayed scan id in live mode is rejected.
#### Needs layer_input_example: example dict fixture; other_scan_id: the replayed scan id.
#### Sets replay_of_scan_id and leaves mode live.
#### Returns nothing.
def test_layer_input_rejects_replay_scan_id_in_live_mode(
    layer_input_example: dict[str, Any], other_scan_id: str
):
    with pytest.raises(ValidationError, match="replay_of_scan_id"):
        LayerInput.model_validate({**layer_input_example, "replay_of_scan_id": other_scan_id})


#### Checks that dates without a time zone are rejected.
#### Needs layer_input_example: example dict fixture; field: the date field to break.
#### Removes the "Z" suffix from the date and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("field", ["created_at", "deadline_at"])
def test_layer_input_rejects_naive_datetime(layer_input_example: dict[str, Any], field: str):
    ## Same moment written without a time zone.
    naive = layer_input_example[field].removesuffix("Z")

    with pytest.raises(ValidationError):
        LayerInput.model_validate({**layer_input_example, field: naive})


#### Checks that a deadline not later than the creation time is rejected.
#### Needs layer_input_example: example dict fixture; deadline: a too-early deadline.
#### Replaces deadline_at and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("deadline", ["2026-11-07T14:40:00.000Z", "2026-11-07T14:39:00.000Z"])
def test_layer_input_rejects_deadline_not_after_creation(
    layer_input_example: dict[str, Any], deadline: str
):
    with pytest.raises(ValidationError, match="deadline_at"):
        LayerInput.model_validate({**layer_input_example, "deadline_at": deadline})


#### Checks that disabled_layers holds only layer ids.
#### Needs layer_input_example: example dict fixture.
#### Puts a malformed id into the list and expects a ValidationError.
#### Returns nothing.
def test_layer_input_rejects_bad_disabled_layer_id(layer_input_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        LayerInput.model_validate({**layer_input_example, "disabled_layers": ["Content-DL"]})


#### Checks that an unknown navigation step type is rejected.
#### Needs no parameters.
#### Validates a step with type "http_304" and expects a ValidationError.
#### Returns nothing.
def test_navigation_step_rejects_unknown_type():
    with pytest.raises(ValidationError):
        NavigationStep.model_validate({"url": "https://a.com/", "type": "http_304"})


#### Checks that creating an input with an unknown field fails, also in a nested model.
#### Needs layer_input_example: example dict fixture.
#### Adds an extra field at the top level and inside target and expects ValidationError.
#### Returns nothing.
def test_layer_input_rejects_unknown_field(layer_input_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        LayerInput.model_validate({**layer_input_example, "deadline": "soon"})
    ## Payload with an extra field inside the nested target.
    nested = {**layer_input_example, "target": {**layer_input_example["target"], "tld": "uk"}}
    with pytest.raises(ValidationError):
        LayerInput.model_validate(nested)


#### Checks that reading an input message ignores unknown fields at every level.
#### Needs layer_input_example and artifacts_example: example dict fixtures.
#### Adds extra fields at the top level, in target and in artifacts, reads the JSON with
#### extra="ignore" and compares with the clean input.
#### Returns nothing.
def test_layer_input_read_ignores_unknown_fields(
    layer_input_example: dict[str, Any], artifacts_example: dict[str, Any]
):
    ## Clean payload with artifacts.
    clean = {**layer_input_example, "artifacts": artifacts_example}
    ## Same payload with fields from a newer sender at three levels.
    noisy = {
        **clean,
        "priority": 3,
        "target": {**clean["target"], "tld_age_days": 12},
        "artifacts": {**artifacts_example, "har": "s3://snapshots/snap-001/net.har"},
    }

    assert LayerInput.model_validate_json(json.dumps(noisy), extra="ignore") == (
        LayerInput.model_validate(clean)
    )


#### Checks that serializing and reading back gives the same input.
#### Needs layer_input_example and artifacts_example: example dict fixtures.
#### Dumps the validated input with artifacts to JSON and validates it again.
#### Returns nothing.
def test_layer_input_json_round_trip(
    layer_input_example: dict[str, Any], artifacts_example: dict[str, Any]
):
    ## Validated input with artifacts.
    layer_input = LayerInput.model_validate({**layer_input_example, "artifacts": artifacts_example})

    assert LayerInput.model_validate_json(layer_input.model_dump_json()) == layer_input
