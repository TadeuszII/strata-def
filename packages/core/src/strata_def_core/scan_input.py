import dataclasses
from collections.abc import Iterable
from datetime import timedelta

from strata_def_contracts import LayerInput, Mode, Origin, Target
from strata_def_features import parse_url

from strata_def_core.ids import new_scan_id
from strata_def_core.layer_runtime import Clock, utc_now
from strata_def_core.resources import load_platforms
from strata_def_core.settings import ScanSettings


#### Builds the input every layer receives for a new top-level live scan of an address.
#### Needs url: the address to scan, absolute http(s); origin: where the request came from;
#### settings: scan time budget; clock: function returning the current aware datetime,
#### utc_now by default; disabled_layers: ids of layers disabled for this scan, none by
#### default.
#### Decomposes the address with parse_url and the shared platform list, converts the
#### features Target dataclass into the contract Target, gives the scan a new UUID version 7
#### and sets deadline_at to the creation moment plus settings.layer_deadline_s. An invalid
#### address raises strata_def_features.UrlParseError (a ValueError) unchanged.
#### Returns the LayerInput with depth 0, mode "live" and no artifacts.
def build_layer_input(
    url: str,
    origin: Origin,
    settings: ScanSettings,
    clock: Clock = utc_now,
    disabled_layers: Iterable[str] = (),
) -> LayerInput:
    ## Decomposed address in the contract form.
    target = Target.model_validate(dataclasses.asdict(parse_url(url, load_platforms())))
    ## Moment the scan was created.
    created_at = clock()
    return LayerInput(
        scan_id=new_scan_id(),
        depth=0,
        mode=Mode.LIVE,
        origin=origin,
        created_at=created_at,
        deadline_at=created_at + timedelta(seconds=settings.layer_deadline_s),
        disabled_layers=list(disabled_layers),
        target=target,
        artifacts=None,
    )
