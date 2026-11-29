from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import model_validator

from strata_def_contracts.common import ContractModel, LayerId, Part, ReasonCode, Role, SemVer


##### Layer manifest read from layer.yaml: identity, place in the system and declared reasons.
##### It has no time limit field; every layer works until deadline_at from its input.
class LayerManifest(ContractModel):
    ## Layer id, e.g. "url_brand"; lowercase letters, digits and underscores.
    id: LayerId
    ## Human-readable layer name.
    name: str
    ## Latin name of the layer, e.g. "Stratum nominis".
    latin: str
    ## Part of the system the layer belongs to.
    part: Part
    ## Whether the layer scores the target or only collects data.
    role: Role
    ## Layer version in SemVer form "X.Y.Z".
    version: SemVer
    ## Data the layer depends on; "snapshot" means it needs artifacts from the Scraper.
    needs: list[Literal["snapshot"]]
    ## Short English description of what the layer checks.
    description: str
    ## Reason codes the layer may emit; each starts with "<id>.".
    reason_codes: list[ReasonCode]

    #### Checks that every declared reason code belongs to this layer.
    #### Needs the validated id and reason_codes fields of the manifest.
    #### Compares the prefix of each code with "<id>." and rejects the first mismatch.
    #### Returns the manifest itself.
    @model_validator(mode="after")
    def _check_reason_code_prefix(self) -> Self:
        ## Prefix every reason code of this layer must start with.
        prefix = f"{self.id}."
        ### Go through the declared codes one by one.
        for code in self.reason_codes:
            ### The code belongs to a different layer: reject the manifest.
            if not code.startswith(prefix):
                raise ValueError(f"reason code {code!r} must start with {prefix!r}")
        return self


#### Reads a layer manifest from a layer.yaml file.
#### Needs path: location of the YAML file.
#### Parses the file with yaml.safe_load and validates the result as a LayerManifest;
#### an invalid file raises pydantic.ValidationError naming each wrong field.
#### Returns the validated LayerManifest.
def load_manifest(path: Path) -> LayerManifest:
    ## Raw content of the YAML file as Python data.
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return LayerManifest.model_validate(data)
