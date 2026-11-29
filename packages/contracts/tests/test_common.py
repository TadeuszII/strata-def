from typing import Any

import pytest
from pydantic import ValidationError
from strata_def_contracts import CONTRACT_VERSION, LayerInput, LayerResult, Verdict
from strata_def_contracts.common import check_contract_version

## Message models that carry contract_version, paired with the fixture name of their example.
MESSAGE_MODELS = [
    (LayerInput, "layer_input_example"),
    (LayerResult, "layer_result_example"),
    (Verdict, "verdict_example"),
]


#### Checks that any minor version of the supported major version is accepted.
#### Needs version: a "1.x" version text from the parametrize list.
#### Calls the contract version check directly.
#### Returns nothing.
@pytest.mark.parametrize("version", ["1.0", "1.1", "1.3", "1.7", "1.12"])
def test_contract_version_same_major_accepted(version: str):
    assert check_contract_version(version) == version


#### Checks that another major version or a malformed text is rejected.
#### Needs version: a wrong version text from the parametrize list.
#### Calls the contract version check directly and expects ValueError.
#### Returns nothing.
@pytest.mark.parametrize("version", ["2.0", "0.9", "abc", "1", "1.0.0", "01.0", ""])
def test_contract_version_other_major_or_bad_format_rejected(version: str):
    with pytest.raises(ValueError):
        check_contract_version(version)


#### Checks that every message model accepts "1.3" and rejects "2.0" and "abc".
#### Needs model: the message model class; fixture_name: name of its example fixture;
#### request: pytest request object used to load the fixture.
#### Validates the example with each contract version in turn.
#### Returns nothing.
@pytest.mark.parametrize(("model", "fixture_name"), MESSAGE_MODELS)
def test_message_models_check_contract_version(
    model: type[LayerInput | LayerResult | Verdict],
    fixture_name: str,
    request: pytest.FixtureRequest,
):
    ## Example payload of the message model.
    example: dict[str, Any] = request.getfixturevalue(fixture_name)

    assert model.model_validate({**example, "contract_version": "1.3"}).contract_version == "1.3"
    ### Each unsupported version must fail validation.
    for version in ("2.0", "abc"):
        with pytest.raises(ValidationError):
            model.model_validate({**example, "contract_version": version})


#### Checks that a message created without contract_version gets CONTRACT_VERSION.
#### Needs model: the message model class; fixture_name: name of its example fixture;
#### request: pytest request object used to load the fixture.
#### Removes contract_version from the example and validates the rest.
#### Returns nothing.
@pytest.mark.parametrize(("model", "fixture_name"), MESSAGE_MODELS)
def test_message_models_default_contract_version(
    model: type[LayerInput | LayerResult | Verdict],
    fixture_name: str,
    request: pytest.FixtureRequest,
):
    ## Example payload of the message model.
    example: dict[str, Any] = request.getfixturevalue(fixture_name)
    del example["contract_version"]

    assert model.model_validate(example).contract_version == CONTRACT_VERSION
