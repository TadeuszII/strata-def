import hashlib
import json
import os
from dataclasses import dataclass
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

## File name of the list of brands in the resources folder.
BRANDS_FILE = "brands.json"

## Format version of the brands file this module reads.
BRANDS_FORMAT_VERSION = 1

## File name of the Unicode confusables data (UTS #39) in the resources folder.
CONFUSABLES_FILE = "confusables.txt"

## The only mapping type in confusables.txt: "MA" (mixed-script, any-case confusable).
CONFUSABLES_TYPE = "MA"

## Number of hex characters of SHA-256 kept in a file fingerprint.
FINGERPRINT_LENGTH = 12

## resources/ folder in the repository root: this module sits in
## packages/core/src/strata_def_core/, four folders below the root.
_REPO_RESOURCES_DIR = Path(__file__).resolve().parents[4] / "resources"


##### One brand that phishing pages impersonate, read from brands.json.
##### Holds the brand name, the domains the brand really owns and the words that point to the
##### brand in an address.
@dataclass(frozen=True)
class Brand:
    ## Display name of the brand, unique in the list.
    brand_name: str
    ## Lowercase domains owned by the brand, without a trailing dot; at least one.
    official_domains: tuple[str, ...]
    ## Lowercase words that point to the brand in an address; may be empty.
    keywords: tuple[str, ...]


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


#### Reads the list of brands shared by the whole system, once per process.
#### Needs the brands.json file in resources_dir():
#### {"format_version": 1, "brands": [{"brand_name": ..., "official_domains": [...],
#### "keywords": [...]}, ...]}.
#### Parses the JSON, checks the file layout and every brand, then builds one Brand per entry
#### in file order; the result is cached until load_brands.cache_clear(). A file that is not
#### valid JSON, has a wrong layout or repeats a brand name raises ValueError naming the file
#### and the problem.
#### Returns a tuple of Brand.
@cache
def load_brands() -> tuple[Brand, ...]:
    ## Location of the brands file.
    path = resources_dir() / BRANDS_FILE
    ## Raw content of the file as Python data.
    data = _read_json(path)
    _check_brands_layout(data, path)
    ## Brands built from the entries of the file.
    brands = tuple(_parse_brand(entry, path) for entry in data["brands"])
    _check_unique_brand_names(brands, path)
    return brands


#### Gives the fingerprint of the list of brands, for artifact_versions of a layer and the
#### metadata of models trained on the list.
#### Needs the brands.json file in resources_dir().
#### Hashes the raw bytes of the file with file_fingerprint, so any change of the file gives a
#### new fingerprint.
#### Returns 12 hex characters.
def brands_fingerprint() -> str:
    return file_fingerprint(resources_dir() / BRANDS_FILE)


#### Reads the Unicode confusables data used to build confusable skeletons, once per process.
#### Needs the confusables.txt file in resources_dir(), the unchanged UTS #39 data file; each
#### data line is "source ; target ; type # comment" with code points written in hex and a
#### target of one or more code points separated by spaces.
#### Reads the file as UTF-8 with an optional BOM, skips empty and comment lines and parses
#### every other line with _parse_confusable_line; the result is cached until
#### load_confusables.cache_clear(). A line in a wrong format or with a type other than
#### CONFUSABLES_TYPE raises ValueError naming the file and the line number.
#### Returns a dict from one source character to its prototype string.
@cache
def load_confusables() -> dict[str, str]:
    ## Location of the confusables file.
    path = resources_dir() / CONFUSABLES_FILE
    ## Prototype of every source character read so far.
    prototypes: dict[str, str] = {}
    ### Visit every line with its 1-based number.
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        ## The line without its comment and surrounding whitespace.
        data = line.split("#", 1)[0].strip()
        ### The line is empty or only a comment: skip it.
        if not data:
            continue
        ## Source character and prototype parsed from the line.
        source, prototype = _parse_confusable_line(data, path, line_number)
        prototypes[source] = prototype
    return prototypes


#### Gives the fingerprint of the confusables data, for artifact_versions of a layer.
#### Needs the confusables.txt file in resources_dir().
#### Hashes the raw bytes of the file with file_fingerprint.
#### Returns 12 hex characters.
def confusables_fingerprint() -> str:
    return file_fingerprint(resources_dir() / CONFUSABLES_FILE)


#### Parses the data part of one line of confusables.txt.
#### Needs data: the line without its comment, not empty; path: location of the file and
#### line_number: 1-based number of the line, both for error messages.
#### Splits the data into three fields at ";", requires exactly one source code point, at
#### least one target code point and the type CONFUSABLES_TYPE, and turns the hex code points
#### into characters. Raises ValueError naming the file and the line at the first broken
#### rule.
#### Returns a (source character, prototype string) pair.
def _parse_confusable_line(data: str, path: Path, line_number: int) -> tuple[str, str]:
    ## The three fields of the line without surrounding whitespace.
    fields = [field.strip() for field in data.split(";")]
    ### The line does not have exactly three fields: reject.
    if len(fields) != 3:
        raise ValueError(f"{path}:{line_number}: expected 'source ; target ; type', got {data!r}")
    ## Raw source, target and type fields.
    source_field, target_field, mapping_type = fields
    ### The type is not the only supported one: reject.
    if mapping_type != CONFUSABLES_TYPE:
        raise ValueError(
            f"{path}:{line_number}: unsupported type {mapping_type!r}, expected "
            f"{CONFUSABLES_TYPE!r}"
        )
    ## Source characters decoded from the source field.
    source = _decode_code_points(source_field, path, line_number)
    ## Prototype decoded from the target field.
    prototype = _decode_code_points(target_field, path, line_number)
    ### The source is not exactly one character or the target is empty: reject.
    if len(source) != 1 or not prototype:
        raise ValueError(
            f"{path}:{line_number}: expected one source code point and at least one target "
            f"code point, got {data!r}"
        )
    return source, prototype


#### Turns a field of hex code points separated by spaces into a string.
#### Needs field: the field text; path: location of the file and line_number: 1-based number
#### of the line, both for error messages.
#### Parses every space-separated token as a hex number and turns it into a character; a
#### token that is not hex or is outside the Unicode range raises ValueError naming the file
#### and the line.
#### Returns the decoded string, "" for an empty field.
def _decode_code_points(field: str, path: Path, line_number: int) -> str:
    ### Decode every token of the field.
    try:
        return "".join(chr(int(token, 16)) for token in field.split())
    ### A token is not a hex number or not a valid code point: reject.
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"{path}:{line_number}: invalid code point in {field!r}") from exc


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


#### Checks the top-level layout of the parsed brands file.
#### Needs data: parsed content of the file; path: its location, for error messages.
#### Requires an object with exactly the keys format_version and brands, format_version equal
#### to BRANDS_FORMAT_VERSION and brands being a list.
#### Raises ValueError at the first broken rule.
#### Returns nothing.
def _check_brands_layout(data: object, path: Path) -> None:
    ### The top level is not a JSON object: reject.
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object, got {type(data).__name__}")
    ### The keys differ from the expected pair: reject.
    if set(data) != {"format_version", "brands"}:
        raise ValueError(f"{path}: expected keys ['brands', 'format_version'], got {sorted(data)}")
    ### The format version is not the supported one: reject.
    if data["format_version"] != BRANDS_FORMAT_VERSION:
        raise ValueError(
            f"{path}: unsupported format_version {data['format_version']!r}, "
            f"expected {BRANDS_FORMAT_VERSION}"
        )
    ### The brands value is not a list: reject.
    if not isinstance(data["brands"], list):
        raise ValueError(f"{path}: 'brands' must be a list")


#### Builds one Brand from an entry of the brands file.
#### Needs entry: one element of the "brands" list; path: location of the file, for error
#### messages.
#### Requires an object with exactly the keys brand_name, official_domains and keywords, a
#### non-empty name, at least one official domain and both lists made of non-empty strings.
#### Raises ValueError naming the file and the entry at the first broken rule.
#### Returns the Brand with the lists turned into tuples.
def _parse_brand(entry: object, path: Path) -> Brand:
    ### The entry is not a JSON object: reject.
    if not isinstance(entry, dict):
        raise ValueError(f"{path}: every brand must be a JSON object, got {entry!r}")
    ### The keys differ from the expected three: reject.
    if set(entry) != {"brand_name", "official_domains", "keywords"}:
        raise ValueError(
            f"{path}: brand keys must be ['brand_name', 'keywords', 'official_domains'], "
            f"got {sorted(entry)}"
        )
    ## Name of the brand as written in the file.
    name = entry["brand_name"]
    ### The name is missing or empty: reject.
    if not isinstance(name, str) or not name:
        raise ValueError(f"{path}: brand_name must be a non-empty string, got {name!r}")
    ## Official domains of the brand as written in the file.
    domains = entry["official_domains"]
    ## Keywords of the brand as written in the file.
    keywords = entry["keywords"]
    ### The domains are not a non-empty list of non-empty strings: reject.
    if not _is_string_list(domains) or not domains:
        raise ValueError(
            f"{path}: brand {name!r}: 'official_domains' must be a non-empty list of "
            "non-empty strings"
        )
    ### The keywords are not a list of non-empty strings: reject.
    if not _is_string_list(keywords):
        raise ValueError(f"{path}: brand {name!r}: 'keywords' must be a list of non-empty strings")
    return Brand(brand_name=name, official_domains=tuple(domains), keywords=tuple(keywords))


#### Tells whether a value is a list of non-empty strings.
#### Needs value: any parsed JSON value.
#### Checks the type of the value and of every element.
#### Returns True for a list (possibly empty) whose elements are all non-empty strings.
def _is_string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


#### Checks that no brand name appears twice in the list.
#### Needs brands: the parsed brands in file order; path: location of the file, for error
#### messages.
#### Walks the brands and remembers the names already seen.
#### Raises ValueError naming the first repeated name.
#### Returns nothing.
def _check_unique_brand_names(brands: tuple[Brand, ...], path: Path) -> None:
    ## Names of the brands checked so far.
    seen: set[str] = set()
    ### Visit every brand in file order.
    for brand in brands:
        ### The name was already seen: reject.
        if brand.brand_name in seen:
            raise ValueError(f"{path}: duplicate brand_name {brand.brand_name!r}")
        seen.add(brand.brand_name)


#### Gives the fingerprint of a data file, for artifact_versions of a layer.
#### Needs path: location of the file.
#### Hashes the raw bytes of the file with SHA-256.
#### Returns the first FINGERPRINT_LENGTH hex characters of the hash.
def file_fingerprint(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:FINGERPRINT_LENGTH]
