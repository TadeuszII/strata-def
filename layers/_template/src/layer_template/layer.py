from pathlib import Path

from strata_def_contracts import Effect, LayerInput, LayerResult, Reason, load_manifest
from strata_def_core.layer_runtime import LayerOutcome, run_layer

## Manifest of this layer, read from layer.yaml in the layer's root folder
## (layers/<layer_id>/layer.yaml, two folders above src/<layer_id>/).
MANIFEST = load_manifest(Path(__file__).resolve().parents[2] / "layer.yaml")


#### Assesses the scan target; EXAMPLE logic to replace with the real checks of a new layer.
#### Needs layer_input: input of the scan; this example reads only the decomposed target.
#### Shows the pattern every layer follows: read the input, compute a raw score 0-100,
#### explain it with reasons coded "<layer_id>.<name>" and add flat features. Here a host
#### written as an IP address scores 50 with one reason; any other host scores 0.
#### Returns the LayerOutcome; run_layer turns it into the LayerResult.
async def assess(layer_input: LayerInput) -> LayerOutcome:
    ## Decomposed address of the scan.
    target = layer_input.target
    ## Flat feature summary of this example: whether the host is an IP address.
    features: dict[str, bool | int | float | str] = {"is_ip": target.is_ip}
    ### The host is an IP address: example of a reason that raises the risk.
    if target.is_ip:
        ## Example reason with the concrete value behind it and an English sentence.
        reason = Reason(
            code="layer_template.example",
            effect=Effect.RAISES,
            params={"host": target.host_ascii},
            text=f"Host {target.host_ascii} is an IP address",
        )
        return LayerOutcome(score=50.0, reasons=[reason], features=features)
    ### The host is a domain name: example of a score without reasons.
    else:
        return LayerOutcome(score=0.0, features=features)


#### Runs this layer for one scan; the only entry point of the layer.
#### Needs layer_input: input of the scan.
#### Passes the manifest and assess to run_layer, which applies the shared rules (disabled
#### layer, passed deadline, exceptions, role check).
#### Returns the LayerResult, or None when the layer is disabled for this scan.
async def run(layer_input: LayerInput) -> LayerResult | None:
    return await run_layer(MANIFEST, assess, layer_input)
