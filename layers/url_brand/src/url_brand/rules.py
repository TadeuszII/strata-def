from dataclasses import dataclass
from pathlib import Path

import yaml

## Names of the points every rules.yaml must define, one per kind of evidence and length.
POINT_NAMES = frozenset(
    {
        "homoglyph",
        "typosquat_permutation",
        "typosquat_similarity",
        "in_userinfo",
        "in_subdomain",
        "in_domain",
        "in_path",
        "in_domain_short",
        "in_subdomain_short",
        "in_userinfo_short",
        "in_path_short",
    }
)

## Names of the whole-number thresholds every rules.yaml must define.
LENGTH_NAMES = (
    "min_name_length",
    "short_name_max_length",
    "similarity_min_length",
    "max_joined_tokens",
)

## Every top-level key of rules.yaml.
TOP_LEVEL_KEYS = frozenset({"points", "similarity_threshold", *LENGTH_NAMES})

## Highest number of points one piece of evidence can give.
MAX_POINTS = 100


##### Points and thresholds of the brand matching rules, read from rules.yaml. One instance
##### is built when the layer is imported.
@dataclass(frozen=True)
class RuleConfig:
    ## Points of every kind of evidence by name, e.g. "homoglyph" or "in_path_short"; 0-100.
    points: dict[str, int]
    ## Shortest brand name, in characters, that takes part in matching.
    min_name_length: int
    ## Longest brand name, in characters, that counts as short.
    short_name_max_length: int
    ## Shortest brand name, in characters, compared approximately.
    similarity_min_length: int
    ## Lowest normalized skeleton similarity, 0-1, counted as typosquatting.
    similarity_threshold: float
    ## Largest number of adjacent tokens joined into one candidate; at least 1.
    max_joined_tokens: int


#### Reads the rule configuration from a YAML file and checks it.
#### Needs path: location of rules.yaml.
#### Parses the file with yaml.safe_load, then checks the keys, the points and the
#### thresholds in turn; the first broken rule raises ValueError naming the file and the
#### problem.
#### Returns the RuleConfig.
def load_config(path: Path) -> RuleConfig:
    ## Parsed content of the file.
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    _check_keys(data, path)
    _check_points(data["points"], path)
    _check_thresholds(data, path)
    return RuleConfig(
        points={name: int(value) for name, value in data["points"].items()},
        min_name_length=data["min_name_length"],
        short_name_max_length=data["short_name_max_length"],
        similarity_min_length=data["similarity_min_length"],
        similarity_threshold=float(data["similarity_threshold"]),
        max_joined_tokens=data["max_joined_tokens"],
    )


#### Checks that the file is a mapping with exactly the expected top-level keys.
#### Needs data: parsed content of the file; path: its location, for error messages.
#### Compares the keys with TOP_LEVEL_KEYS.
#### Returns nothing.
def _check_keys(data: object, path: Path) -> None:
    ### The file is not a mapping: reject.
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping, got {type(data).__name__}")
    ### Keys are missing or unknown: reject, naming both groups.
    if set(data) != TOP_LEVEL_KEYS:
        raise ValueError(
            f"{path}: missing keys {sorted(TOP_LEVEL_KEYS - set(data))}, "
            f"unknown keys {sorted(set(data) - TOP_LEVEL_KEYS)}"
        )


#### Checks the points section.
#### Needs points: value of the "points" key; path: location of the file, for error messages.
#### Requires a mapping with exactly the names of POINT_NAMES and every value a whole
#### number from 0 to MAX_POINTS (a bool is not accepted as a number).
#### Returns nothing.
def _check_points(points: object, path: Path) -> None:
    ### The section is not a mapping with exactly the expected names: reject.
    if not isinstance(points, dict) or set(points) != POINT_NAMES:
        raise ValueError(f"{path}: 'points' must define exactly {sorted(POINT_NAMES)}")
    ### Check every value.
    for name, value in points.items():
        ### The value is not a whole number in range: reject.
        if not _is_int(value) or not 0 <= value <= MAX_POINTS:
            raise ValueError(
                f"{path}: points.{name} must be a whole number 0-{MAX_POINTS}, got {value!r}"
            )


#### Checks the length thresholds and the similarity threshold.
#### Needs data: parsed content of the file; path: its location, for error messages.
#### Requires every name of LENGTH_NAMES to be a whole number of at least 1 and
#### similarity_threshold to be a number from 0 to 1.
#### Returns nothing.
def _check_thresholds(data: dict, path: Path) -> None:
    ### Check every length threshold.
    for name in LENGTH_NAMES:
        ### The value is not a positive whole number: reject.
        if not _is_int(data[name]) or data[name] < 1:
            raise ValueError(f"{path}: {name} must be a whole number >= 1, got {data[name]!r}")
    ## Similarity threshold as written in the file.
    threshold = data["similarity_threshold"]
    ### The threshold is not a number from 0 to 1: reject.
    if not isinstance(threshold, int | float) or isinstance(threshold, bool):
        raise ValueError(f"{path}: similarity_threshold must be a number, got {threshold!r}")
    ### The threshold is outside 0-1: reject.
    if not 0 <= threshold <= 1:
        raise ValueError(f"{path}: similarity_threshold must be 0-1, got {threshold!r}")


#### Tells whether a parsed value is a whole number.
#### Needs value: any parsed YAML value.
#### Accepts int but not bool, which YAML gives for true/false.
#### Returns True for a whole number.
def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
