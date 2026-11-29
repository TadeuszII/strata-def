import os
import re
from dataclasses import dataclass

from strata_def_contracts.common import LAYER_ID_PATTERN

## Environment variable with the longest address the API accepts, in characters.
MAX_URL_LENGTH_ENV = "API_MAX_URL_LENGTH"

## Environment variable with the layer ids disabled in research scans, separated by commas.
RESEARCH_DISABLED_LAYERS_ENV = "RESEARCH_DISABLED_LAYERS"

## Environment variable with the address the server listens on.
HOST_ENV = "API_HOST"

## Environment variable with the port the server listens on.
PORT_ENV = "API_PORT"

## Default longest accepted address, in characters.
DEFAULT_MAX_URL_LENGTH = 2048

## Default layers disabled in research scans: the blocklist would know the answers, because
## the collector takes phishing addresses from the same lists.
DEFAULT_RESEARCH_DISABLED_LAYERS = "url_blocklist"

## Default listening address: only the local machine.
DEFAULT_HOST = "127.0.0.1"

## Default listening port.
DEFAULT_PORT = 8000


##### Settings of the HTTP API: address length limit, layers disabled in research scans and
##### where the server listens.
@dataclass(frozen=True)
class ApiSettings:
    ## Longest accepted address, in characters; greater than 0.
    max_url_length: int = DEFAULT_MAX_URL_LENGTH
    ## Layer ids disabled in scans with origin "collector"; empty means none.
    research_disabled_layers: tuple[str, ...] = (DEFAULT_RESEARCH_DISABLED_LAYERS,)
    ## Address the server listens on.
    host: str = DEFAULT_HOST
    ## Port the server listens on, 1-65535.
    port: int = DEFAULT_PORT

    #### Checks the settings when they are created.
    #### Needs max_url_length, research_disabled_layers and port.
    #### Requires a positive length limit, research layer ids in layer id form and a port in
    #### range, so a typo fails at start instead of in every research scan.
    #### Raises ValueError naming the variable when a rule is broken.
    #### Returns nothing.
    def __post_init__(self) -> None:
        ### The length limit is zero or negative: reject.
        if self.max_url_length <= 0:
            raise ValueError(f"{MAX_URL_LENGTH_ENV} must be greater than 0")
        ### Go through the research layer ids one by one.
        for layer_id in self.research_disabled_layers:
            ### The id is not in layer id form: reject.
            if re.fullmatch(LAYER_ID_PATTERN, layer_id) is None:
                raise ValueError(f"{RESEARCH_DISABLED_LAYERS_ENV}: {layer_id!r} is not a layer id")
        ### The port is outside the valid range: reject.
        if not 1 <= self.port <= 65535:
            raise ValueError(f"{PORT_ENV} must be between 1 and 65535, got {self.port}")


#### Reads the API settings from the environment.
#### Needs the environment variables API_MAX_URL_LENGTH, RESEARCH_DISABLED_LAYERS, API_HOST and
#### API_PORT; each one that is missing takes its default. An empty
#### RESEARCH_DISABLED_LAYERS means no layer is disabled; the other variables treat an empty
#### value as missing.
#### Raises ValueError when a number cannot be read or is out of range.
#### Returns the ApiSettings.
def load_api_settings() -> ApiSettings:
    return ApiSettings(
        max_url_length=_read_int(MAX_URL_LENGTH_ENV, DEFAULT_MAX_URL_LENGTH),
        research_disabled_layers=_split_layer_ids(
            os.environ.get(RESEARCH_DISABLED_LAYERS_ENV, DEFAULT_RESEARCH_DISABLED_LAYERS)
        ),
        host=os.environ.get(HOST_ENV, "").strip() or DEFAULT_HOST,
        port=_read_int(PORT_ENV, DEFAULT_PORT),
    )


#### Splits a comma-separated list of layer ids.
#### Needs text: the list as written, e.g. "url_blocklist, url_ml".
#### Strips spaces around each id and drops empty entries.
#### Returns the ids in order; empty for an empty text.
def _split_layer_ids(text: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in text.split(",") if part.strip())


#### Reads one whole number from the environment.
#### Needs name: the environment variable; default: value used when it is missing or empty.
#### Parses the text as an int; text that is not a whole number raises ValueError with the
#### name.
#### Returns the number.
def _read_int(name: str, default: int) -> int:
    ## Text of the variable with surrounding spaces removed, "" when it is not set.
    text = os.environ.get(name, "").strip()
    ### The variable is missing or empty: use the default.
    if not text:
        return default
    ### Parse the text as a whole number.
    try:
        return int(text)
    ### The text is not a whole number: report the variable and its value.
    except ValueError as exc:
        raise ValueError(f"{name} must be a whole number, got {text!r}") from exc
