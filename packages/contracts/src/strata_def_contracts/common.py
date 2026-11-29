import re
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

## Version of the contract written by this package; "major.minor".
CONTRACT_VERSION = "1.0"

## Maximum number of reasons in a single layer result.
MAX_REASONS = 10

## Maximum number of entries in the flat features summary of a layer result.
MAX_FEATURES = 50

## Maximum length, in characters, of a text value in the features summary.
MAX_FEATURE_TEXT = 256

## Maximum size, in bytes, of one serialized message on the queue (64 KiB).
MAX_MESSAGE_BYTES = 64 * 1024

## Pattern of a layer id: lowercase letters, digits and underscores, starting with a letter.
LAYER_ID_PATTERN = r"^[a-z][a-z0-9_]*$"

## Pattern of a reason code: "<layer_id>.<name>", both parts in layer id form.
REASON_CODE_PATTERN = r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"

## Pattern of a semantic version "X.Y.Z" with non-negative integers.
SEMVER_PATTERN = r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"

## Compiled pattern of a contract version "major.minor"; group 1 is the major part.
_CONTRACT_VERSION_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)$")


##### Part of the system a layer belongs to: I (URL only), IIa and IIb (site and content).
class Part(StrEnum):
    I = "I"  # noqa: E741
    IIA = "IIa"
    IIB = "IIb"


##### Role of a layer: an assessor produces a score, a collector only gathers data.
class Role(StrEnum):
    ASSESSOR = "assessor"
    COLLECTOR = "collector"


##### How a scan runs: live against the real site, or replay of stored artifacts.
class Mode(StrEnum):
    LIVE = "live"
    REPLAY = "replay"


##### Where the scan request came from.
class Origin(StrEnum):
    EXTENSION_CLICK = "extension_click"
    INTERSTITIAL = "interstitial"
    MANUAL = "manual"
    API = "api"
    COLLECTOR = "collector"
    REPLAY = "replay"


##### Outcome of one layer for one scan.
class Status(StrEnum):
    OK = "ok"
    ERROR = "error"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"


##### Why a layer was skipped; set only together with status "skipped".
class SkipReason(StrEnum):
    DISABLED = "disabled"
    DEPENDENCY_FAILED = "dependency_failed"
    DEADLINE_PASSED = "deadline_passed"
    NOT_APPLICABLE = "not_applicable"


##### Who wrote a layer result: the layer itself or the aggregator as a substitute.
class ResultSource(StrEnum):
    LAYER = "layer"
    AGGREGATOR = "aggregator"


##### Direction in which a reason moves the risk.
class Effect(StrEnum):
    RAISES = "raises"
    LOWERS = "lowers"


##### Final decision returned to the user.
class VerdictValue(StrEnum):
    ALLOW = "ALLOW"
    WARN = "WARN"
    BLOCK = "BLOCK"


##### What the verdict is based on: fresh layer results, a cached verdict or the allowlist.
class VerdictSource(StrEnum):
    LAYERS = "layers"
    CACHE = "cache"
    ALLOWLIST = "allowlist"


##### Input mode in which the judge received layer results.
class JudgeInputMode(StrEnum):
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"


#### Checks that a contract version string is readable by this package.
#### Needs value: the version text sent by another part of the system, "major.minor".
#### Matches the "major.minor" format and compares the major part with CONTRACT_VERSION;
#### any minor version of the same major is accepted.
#### Returns the unchanged value.
def check_contract_version(value: str) -> str:
    ## Match of the version text against the "major.minor" pattern, or None.
    match = _CONTRACT_VERSION_RE.match(value)
    ### The text is not in "major.minor" form: reject it.
    if match is None:
        raise ValueError(f"contract_version must be 'major.minor', got {value!r}")
    ## Major part of the version this package writes.
    supported_major = CONTRACT_VERSION.split(".")[0]
    ### The major part differs from the supported one: the message cannot be read safely.
    if match.group(1) != supported_major:
        raise ValueError(f"unsupported contract_version {value!r}, expected {supported_major}.x")
    return value


## Contract version field type: "major.minor" with the supported major version.
ContractVersion = Annotated[str, AfterValidator(check_contract_version)]

## Layer id field type, e.g. "url_brand".
LayerId = Annotated[str, StringConstraints(pattern=LAYER_ID_PATTERN)]

## Reason code field type, e.g. "url_brand.typosquat".
ReasonCode = Annotated[str, StringConstraints(pattern=REASON_CODE_PATTERN)]

## Semantic version field type "X.Y.Z".
SemVer = Annotated[str, StringConstraints(pattern=SEMVER_PATTERN)]


##### Base of every contract model; rejects unknown fields when an object is created.
##### Messages from other parts of the system are read with
##### model_validate_json(data, extra="ignore"), which ignores unknown fields at every level.
class ContractModel(BaseModel):
    ## Shared model configuration: unknown fields are an error.
    model_config = ConfigDict(extra="forbid")
