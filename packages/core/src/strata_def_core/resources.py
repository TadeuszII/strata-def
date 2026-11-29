import hashlib
import json
import os
from functools import cache
from pathlib import Path

from strata_def_features import PlatformList

## Name of the environment variable that points to the resources folder (used by Docker images).
RESOURCES_DIR_ENV = "STRATA_RESOURCES_DIR"

## File name of the list of hosting platforms in the resources folder.
PLATFORMS_FILE = "platforms.json"

## File name of the list of link shorteners in the resources folder.
SHORTENERS_FILE = "shorteners.json"

## Format version of the shorteners file this module reads.
SHORTENERS_FORMAT_VERSION = 1

## Number of hex characters of SHA-256 kept in a file fingerprint.
FINGERPRINT_LENGTH = 12

## resources/ folder in the repository root: this module sits in
## packages/core/src/strata_def_core/, four folders below the root.
_REPO_RESOURCES_DIR = Path(__file__).resolve().parents[4] / "resources"


#### Finds the folder with the shared reference lists.
#### Needs the environment variable STRATA_RESOURCES_DIR, read on every call.
#### Uses the variable when it is set and not empty, otherwise the resources/ folder in the
#### repository root.
#### Returns the folder path; its existence is not checked here.
def resources_dir() -> Path:
    ## Value of the environment variable, "" when it is not set.
    configured = os.environ.get(RESOURCES_DIR_ENV, "")
    ### The variable points to a folder: use it.
    if configured:
        return Path(configured)
    ### The variable is missing or empty: use the folder in the repository root.
    else:
        return _REPO_RESOURCES_DIR


#### Reads the list of hosting platforms used by parse_url, once per process.
#### Needs the platforms.json file in resources_dir(), in the format_version 1 layout of
#### strata_def_features.
#### Parses the file with PlatformList.from_json, which rejects an unknown format version or
#### unknown keys with ValueError; the result is cached until load_platforms.cache_clear().
#### Returns the PlatformList.
@cache
def load_platforms() -> PlatformList:
    return PlatformList.from_json(resources_dir() / PLATFORMS_FILE)


#### Gives the fingerprint of the list of hosting platforms.
#### Needs the platform list from load_platforms().
#### Reads PlatformList.fingerprint, computed from the normalized list, so the same meaning
#### gives the same fingerprint whatever the file layout.
#### Returns 12 hex characters.
def platforms_fingerprint() -> str:
    return load_platforms().fingerprint


#### Reads the list of link shorteners shared by the whole system, once per process.
#### Needs the shorteners.json file in resources_dir():
#### {"format_version": 1, "shorteners": ["bit.ly", ...]}.
#### Parses the JSON, checks its layout and lowercases every name; the result is cached until
#### load_shorteners.cache_clear(). A file that is not valid JSON or has a wrong layout raises
#### ValueError naming the file and the problem.
#### Returns a frozenset of lowercase registrable domains.
@cache
def load_shorteners() -> frozenset[str]:
    ## Location of the shorteners file.
    path = resources_dir() / SHORTENERS_FILE
    ## Raw content of the file as Python data.
    data = _read_json(path)
    _check_shorteners_layout(data, path)
    return frozenset(name.lower() for name in data["shorteners"])


#### Reads a JSON file.
#### Needs path: location of the file.
#### Parses the file as UTF-8 JSON; a parse error becomes ValueError with the file name.
#### Returns the parsed Python data.
def _read_json(path: Path) -> object:
    ### Parse the file.
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    ### The file is not valid JSON: report the file and the position of the error.
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not valid JSON: {exc}") from exc


#### Checks the layout of the parsed shorteners file.
#### Needs data: parsed content of the file; path: its location, for error messages.
#### Requires an object with exactly the keys format_version and shorteners, format_version
#### equal to SHORTENERS_FORMAT_VERSION and shorteners being a list of non-empty strings.
#### Raises ValueError at the first broken rule.
#### Returns nothing.
def _check_shorteners_layout(data: object, path: Path) -> None:
    ### The top level is not a JSON object: reject.
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object, got {type(data).__name__}")
    ### The keys differ from the expected pair: reject.
    if set(data) != {"format_version", "shorteners"}:
        raise ValueError(
            f"{path}: expected keys ['format_version', 'shorteners'], got {sorted(data)}"
        )
    ### The format version is not the supported one: reject.
    if data["format_version"] != SHORTENERS_FORMAT_VERSION:
        raise ValueError(
            f"{path}: unsupported format_version {data['format_version']!r}, "
            f"expected {SHORTENERS_FORMAT_VERSION}"
        )
    ## The list of shortener names as written in the file.
    names = data["shorteners"]
    ### The list is not a list of non-empty strings: reject.
    if not isinstance(names, list) or not all(isinstance(n, str) and n for n in names):
        raise ValueError(f"{path}: 'shorteners' must be a list of non-empty strings")


#### Gives the fingerprint of a data file, for artifact_versions of a layer.
#### Needs path: location of the file.
#### Hashes the raw bytes of the file with SHA-256.
#### Returns the first FINGERPRINT_LENGTH hex characters of the hash.
def file_fingerprint(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:FINGERPRINT_LENGTH]
