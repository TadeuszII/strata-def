import math
import os
from dataclasses import dataclass

## Environment variable with the total time limit of a scan, in seconds.
SCAN_TIMEOUT_ENV = "SCAN_TIMEOUT_S"

## Environment variable with the time layers may work, counted from the scan creation, in
## seconds.
LAYER_DEADLINE_ENV = "LAYER_DEADLINE_S"

## Environment variable with the time kept for the judge after the layer deadline, in seconds.
JUDGE_RESERVE_ENV = "JUDGE_RESERVE_S"

## Default total time limit of a scan, in seconds.
DEFAULT_SCAN_TIMEOUT_S = 60.0

## Default time layers may work, in seconds.
DEFAULT_LAYER_DEADLINE_S = 50.0

## Default time kept for the judge, in seconds.
DEFAULT_JUDGE_RESERVE_S = 10.0


##### Time budget of one scan: the total limit, split into the time for layers and the reserve
##### for the judge. The split must add up to the total and every part must be positive.
@dataclass(frozen=True)
class ScanSettings:
    ## Total time limit of a scan, in seconds.
    scan_timeout_s: float = DEFAULT_SCAN_TIMEOUT_S
    ## Time layers may work, in seconds; deadline_at = created_at + this value.
    layer_deadline_s: float = DEFAULT_LAYER_DEADLINE_S
    ## Time kept for the judge after the layer deadline, in seconds.
    judge_reserve_s: float = DEFAULT_JUDGE_RESERVE_S

    #### Checks the rules of the time budget when the settings are created.
    #### Needs the three fields of the settings.
    #### Requires every value to be greater than zero and the layer time plus the judge reserve
    #### to equal the total limit (compared with a float tolerance).
    #### Raises ValueError naming the variables when a rule is broken.
    #### Returns nothing.
    def __post_init__(self) -> None:
        ## Each setting with the name of its environment variable.
        named_values = {
            SCAN_TIMEOUT_ENV: self.scan_timeout_s,
            LAYER_DEADLINE_ENV: self.layer_deadline_s,
            JUDGE_RESERVE_ENV: self.judge_reserve_s,
        }
        ### Go through the settings one by one.
        for name, value in named_values.items():
            ### The value is zero or negative: reject.
            if value <= 0:
                raise ValueError(f"{name} must be greater than 0, got {value}")
        ### The layer time and the judge reserve do not add up to the total limit: reject.
        if not math.isclose(self.layer_deadline_s + self.judge_reserve_s, self.scan_timeout_s):
            raise ValueError(
                f"{LAYER_DEADLINE_ENV} + {JUDGE_RESERVE_ENV} must equal {SCAN_TIMEOUT_ENV}, got "
                f"{self.layer_deadline_s} + {self.judge_reserve_s} != {self.scan_timeout_s}"
            )


#### Reads the scan time budget from the environment.
#### Needs the environment variables SCAN_TIMEOUT_S, LAYER_DEADLINE_S and JUDGE_RESERVE_S;
#### each one that is missing or empty takes its default (60, 50 and 10 seconds).
#### Parses every value as a number of seconds and builds ScanSettings, which checks the rules.
#### Raises ValueError when a value is not a number or a rule is broken.
#### Returns the ScanSettings.
def load_scan_settings() -> ScanSettings:
    return ScanSettings(
        scan_timeout_s=_read_seconds(SCAN_TIMEOUT_ENV, DEFAULT_SCAN_TIMEOUT_S),
        layer_deadline_s=_read_seconds(LAYER_DEADLINE_ENV, DEFAULT_LAYER_DEADLINE_S),
        judge_reserve_s=_read_seconds(JUDGE_RESERVE_ENV, DEFAULT_JUDGE_RESERVE_S),
    )


#### Reads one number of seconds from the environment.
#### Needs name: the environment variable; default: seconds used when it is missing or empty.
#### Parses the text as a float; text that is not a number raises ValueError with the name.
#### Returns the number of seconds.
def _read_seconds(name: str, default: float) -> float:
    ## Text of the variable with surrounding spaces removed, "" when it is not set.
    text = os.environ.get(name, "").strip()
    ### The variable is missing or empty: use the default.
    if not text:
        return default
    ### Parse the text as a number.
    try:
        return float(text)
    ### The text is not a number: report the variable and its value.
    except ValueError as exc:
        raise ValueError(f"{name} must be a number of seconds, got {text!r}") from exc
