import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from strata_def_contracts import LayerInput, Mode, Origin, Target
from strata_def_core.resources import load_brands, load_confusables, load_platforms
from strata_def_features import parse_url
from url_brand.layer import CONFIG
from url_brand.permutations import PermutationHit, build_permutation_table
from url_brand.references import BrandReferences, load_references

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


#### Prepares the reference names and the permutation table of the repository brand list
#### once for the whole module.
#### Needs no parameters; reads the repository resources folder.
#### Clears the caches of the lists, the reference names and the table, then builds the
#### reference names and the table with STRATA_RESOURCES_DIR removed, so the module never
#### sees a temporary list left by another test file; both stay cached for assess.
#### Returns the (BrandReferences, permutation table) pair.
@pytest.fixture(scope="module")
def brand_data() -> tuple[BrandReferences, dict[str, tuple[PermutationHit, ...]]]:
    ### Read the repository lists even when the environment points elsewhere.
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("STRATA_RESOURCES_DIR", raising=False)
        load_brands.cache_clear()
        load_confusables.cache_clear()
        load_platforms.cache_clear()
        load_references.cache_clear()
        build_permutation_table.cache_clear()
        return load_references(CONFIG.min_name_length), build_permutation_table()
