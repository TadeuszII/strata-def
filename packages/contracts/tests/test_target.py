import json
from typing import Any

import pytest
from pydantic import ValidationError
from strata_def_contracts import Target


#### Checks that the decomposed example address passes validation.
#### Needs target_example: decomposed target dict fixture.
#### Validates the dict and compares two fields.
#### Returns nothing.
def test_target_example_valid(target_example: dict[str, Any]):
    ## Validated target.
    target = Target.model_validate(target_example)

    assert target.registrable_domain == "paypa1.co.uk"
    assert target.port is None


#### Checks that only http and https schemes are accepted.
#### Needs target_example: decomposed target dict fixture; scheme: wrong scheme.
#### Replaces the scheme and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("scheme", ["ftp", "HTTPS", "javascript", ""])
def test_target_rejects_other_scheme(target_example: dict[str, Any], scheme: str):
    with pytest.raises(ValidationError):
        Target.model_validate({**target_example, "scheme": scheme})


#### Checks that ports at both ends of the range are accepted.
#### Needs target_example: decomposed target dict fixture; port: a valid port.
#### Replaces the port and validates.
#### Returns nothing.
@pytest.mark.parametrize("port", [1, 8080, 65535])
def test_target_accepts_port_in_range(target_example: dict[str, Any], port: int):
    assert Target.model_validate({**target_example, "port": port}).port == port


#### Checks that ports outside 1-65535 are rejected.
#### Needs target_example: decomposed target dict fixture; port: an invalid port.
#### Replaces the port and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize("port", [0, -1, 65536])
def test_target_rejects_port_out_of_range(target_example: dict[str, Any], port: int):
    with pytest.raises(ValidationError):
        Target.model_validate({**target_example, "port": port})


#### Checks that a missing text field must be "" and not None.
#### Needs target_example: decomposed target dict fixture.
#### Sets subdomain to None and expects a ValidationError.
#### Returns nothing.
def test_target_rejects_none_text(target_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        Target.model_validate({**target_example, "subdomain": None})


#### Checks that creating a target with an unknown field fails.
#### Needs target_example: decomposed target dict fixture.
#### Adds a misspelled field and expects a ValidationError.
#### Returns nothing.
def test_target_rejects_unknown_field(target_example: dict[str, Any]):
    with pytest.raises(ValidationError):
        Target.model_validate({**target_example, "registrable_domian": "x.com"})


#### Checks that reading a target message ignores an unknown field.
#### Needs target_example: decomposed target dict fixture.
#### Serializes the example with an extra field and reads it with extra="ignore".
#### Returns nothing.
def test_target_read_ignores_unknown_field(target_example: dict[str, Any]):
    ## JSON message with a field from a newer sender.
    data = json.dumps({**target_example, "tld_age_days": 12})

    assert Target.model_validate_json(data, extra="ignore") == Target(**target_example)


#### Checks that serializing and reading back gives the same target.
#### Needs target_example: decomposed target dict fixture.
#### Dumps the validated target to JSON and validates it again.
#### Returns nothing.
def test_target_json_round_trip(target_example: dict[str, Any]):
    ## Validated target.
    target = Target.model_validate(target_example)

    assert Target.model_validate_json(target.model_dump_json()) == target
