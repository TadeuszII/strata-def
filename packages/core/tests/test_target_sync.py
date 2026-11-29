import dataclasses

import pytest
import strata_def_contracts
import strata_def_features
from strata_def_features import PlatformList, parse_url

## Addresses covering a multi-label suffix, userinfo, a platform page, an obfuscated IP
## and an IDN host.
SAMPLE_URLS = [
    "https://paypa1.co.uk/login?session=abc",
    "https://www.paypal.com@evil.com/x",
    "https://jan.github.io/",
    "http://3105293317/",
    "https://xn--pypal-4ve.com/",
    "http://shop.example.com:8080/cart",
]


#### Builds an empty platform list for parse_url.
#### Needs no parameters.
#### Uses the format_version 1 layout with no path or subdomain platforms.
#### Returns the PlatformList.
@pytest.fixture
def platforms() -> PlatformList:
    return PlatformList.from_dict(
        {"format_version": 1, "path_platforms": [], "subdomain_platforms": []}
    )


#### Checks that the contract Target and the features Target have the same fields in the
#### same order.
#### Needs no parameters.
#### Compares the dataclass field names with the Pydantic model field names.
#### Returns nothing.
def test_target_fields_match_features_dataclass():
    ## Field names of the dataclass returned by parse_url, in order.
    features_fields = [field.name for field in dataclasses.fields(strata_def_features.Target)]
    ## Field names of the contract model, in order.
    contract_fields = list(strata_def_contracts.Target.model_fields)

    assert contract_fields == features_fields


#### Checks that the output of parse_url passes contract validation without changes.
#### Needs platforms: empty platform list fixture; url: a sample address.
#### Parses the address, turns the dataclass into a dict and validates it as the contract
#### Target, then compares the round trip with the original dict.
#### Returns nothing.
@pytest.mark.parametrize("url", SAMPLE_URLS)
def test_parse_url_output_validates_as_contract_target(platforms: PlatformList, url: str):
    ## Decomposed address as a plain dict.
    parsed = dataclasses.asdict(parse_url(url, platforms))

    ## Contract model built from the parse_url output.
    target = strata_def_contracts.Target.model_validate(parsed)

    assert target.model_dump() == parsed
