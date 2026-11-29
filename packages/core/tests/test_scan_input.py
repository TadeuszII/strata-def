import dataclasses
from datetime import UTC, datetime, timedelta

import pytest
from strata_def_contracts import Mode, Origin
from strata_def_core.resources import load_platforms
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings
from strata_def_features import UrlParseError, parse_url

## Address with a multi-label suffix, a path and a query.
URL = "https://paypa1.co.uk/login?session=abc"

## Fixed moment shown by the fake clock.
NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)


#### Gives a fake clock that always shows NOW.
#### Needs no parameters.
#### Returns the fixed moment.
def _fixed_clock() -> datetime:
    return NOW


#### Checks that every target field matches what parse_url gives for the address.
#### Needs no parameters.
#### Builds the input and compares its target with the parse_url dataclass as a dict.
#### Returns nothing.
def test_build_layer_input_target_matches_parse_url():
    ## Input built for the address.
    layer_input = build_layer_input(URL, Origin.MANUAL, ScanSettings(), _fixed_clock)

    assert layer_input.target.model_dump() == dataclasses.asdict(parse_url(URL, load_platforms()))
    assert layer_input.target.registrable_domain == "paypa1.co.uk"
    assert layer_input.target.suffix == "co.uk"
    assert layer_input.target.url_redacted == "https://paypa1.co.uk/login"


#### Checks that created_at comes from the clock and deadline_at is 50 seconds later.
#### Needs no parameters.
#### Builds the input with default settings and the fake clock.
#### Returns nothing.
def test_build_layer_input_sets_deadline_from_settings():
    ## Input built at NOW.
    layer_input = build_layer_input(URL, Origin.MANUAL, ScanSettings(), _fixed_clock)

    assert layer_input.created_at == NOW
    assert layer_input.deadline_at == NOW + timedelta(seconds=50)


#### Checks the fixed fields of a new top-level live scan and a version 7 scan id.
#### Needs no parameters.
#### Builds the input and reads the scan identity fields.
#### Returns nothing.
def test_build_layer_input_creates_top_level_live_scan():
    ## Input built for the address.
    layer_input = build_layer_input(URL, Origin.MANUAL, ScanSettings(), _fixed_clock)

    assert layer_input.scan_id.version == 7
    assert layer_input.mode is Mode.LIVE
    assert layer_input.depth == 0
    assert layer_input.parent_scan_id is None
    assert layer_input.artifacts is None


#### Checks that origin and disabled layers are carried into the input.
#### Needs no parameters.
#### Builds the input from the extension with one layer disabled.
#### Returns nothing.
def test_build_layer_input_carries_origin_and_disabled_layers():
    ## Input built with a disabled layer.
    layer_input = build_layer_input(
        URL,
        Origin.EXTENSION_CLICK,
        ScanSettings(),
        _fixed_clock,
        disabled_layers=("url_lexical",),
    )

    assert layer_input.origin is Origin.EXTENSION_CLICK
    assert layer_input.disabled_layers == ["url_lexical"]


#### Checks that two scans get different ids.
#### Needs no parameters.
#### Builds the input twice for the same address.
#### Returns nothing.
def test_build_layer_input_gives_each_scan_new_id():
    ## Ids of two scans of the same address.
    ids = {build_layer_input(URL, Origin.MANUAL, ScanSettings()).scan_id for _ in range(2)}

    assert len(ids) == 2


#### Checks that an invalid address raises the parse_url error unchanged.
#### Needs url: an address parse_url rejects.
#### Builds the input and expects UrlParseError.
#### Returns nothing.
@pytest.mark.parametrize("url", ["", "ftp://example.com/", "https://"])
def test_build_layer_input_passes_parse_error_through(url: str):
    ### The address is invalid: parse_url's error must reach the caller.
    with pytest.raises(UrlParseError):
        build_layer_input(url, Origin.MANUAL, ScanSettings(), _fixed_clock)
