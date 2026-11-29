import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from strata_def_contracts import LayerInput, Mode, Origin, Target
from strata_def_core.resources import load_platforms
from strata_def_features import parse_url

## Real UUID version 7 used as the id of the scan in tests.
SCAN_ID = "019a5e2b-6c00-7a3e-8f21-4b5c6d7e8f90"


#### Provides a function that decomposes an address into the contract Target.
#### Needs no parameters; uses the repository platform list from core.
#### The returned function parses the address with parse_url and validates the dataclass as
#### the contract Target, the way the system builds the input of a layer.
#### Returns the function url -> Target.
@pytest.fixture
def make_target() -> Callable[[str], Target]:
    #### Decomposes one address.
    #### Needs url: absolute http(s) address.
    #### Parses it with the repository platform list and converts the result.
    #### Returns the Target.
    def make(url: str) -> Target:
        return Target.model_validate(dataclasses.asdict(parse_url(url, load_platforms())))

    return make


#### Provides a function that builds the input of a live top-level scan for an address.
#### Needs make_target: fixture decomposing an address.
#### The returned function uses the current UTC time and a 50-second deadline, so run, which
#### reads the real clock, starts before the deadline.
#### Returns the function url -> LayerInput.
@pytest.fixture
def make_input(make_target: Callable[[str], Target]) -> Callable[[str], LayerInput]:
    #### Builds the scan input for one address.
    #### Needs url: absolute http(s) address.
    #### Decomposes the address and wraps it in a LayerInput created now.
    #### Returns the LayerInput.
    def make(url: str) -> LayerInput:
        ## Moment the scan was created.
        created_at = datetime.now(UTC)
        return LayerInput(
            scan_id=SCAN_ID,
            mode=Mode.LIVE,
            origin=Origin.MANUAL,
            created_at=created_at,
            deadline_at=created_at + timedelta(seconds=50),
            target=make_target(url),
        )

    return make
