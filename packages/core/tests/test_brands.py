import hashlib
import json
from pathlib import Path

import pytest
from strata_def_core.resources import (
    Brand,
    brands_fingerprint,
    load_brands,
    load_platforms,
    resources_dir,
)
from strata_def_features import parse_url, private_suffixes_under

## Number of brands in the repository list: 122 from the old system and 10 added.
REPO_BRAND_COUNT = 132

## Smallest valid brands file, used as the base of the broken files.
VALID_FILE = {
    "format_version": 1,
    "brands": [{"brand_name": "Example", "official_domains": ["example.com"], "keywords": []}],
}


#### Clears the cached lists before and after every test.
#### Needs no parameters.
#### Calls cache_clear on the brand and platform loaders around the test, so a test that
#### points STRATA_RESOURCES_DIR elsewhere does not leak its lists into other tests.
#### Returns nothing (yields once to run the test).
@pytest.fixture(autouse=True)
def _clear_caches():
    load_brands.cache_clear()
    load_platforms.cache_clear()
    yield
    load_brands.cache_clear()
    load_platforms.cache_clear()


#### Lists every official domain of every brand in the repository list.
#### Needs no parameters; reads resources/brands.json directly, before any test runs.
#### Walks the brands in file order and pairs each domain with its brand name.
#### Returns a list of (brand_name, domain) pairs.
def _repo_official_domains() -> list[tuple[str, str]]:
    ## Parsed repository brands file.
    data = json.loads((resources_dir() / "brands.json").read_text(encoding="utf-8"))
    return [
        (brand["brand_name"], domain)
        for brand in data["brands"]
        for domain in brand["official_domains"]
    ]


## Every (brand_name, domain) pair of the repository list, for parametrized tests.
REPO_OFFICIAL_DOMAINS = _repo_official_domains()


#### Writes a brands file into a temporary folder and points STRATA_RESOURCES_DIR to it.
#### Needs tmp_path: pytest's temporary folder; monkeypatch: pytest's environment patcher.
#### Returns a function that takes the file content (any JSON-serializable value, or text
#### written as is) and writes brands.json.
@pytest.fixture
def write_brands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRATA_RESOURCES_DIR", str(tmp_path))

    #### Writes brands.json into the temporary resources folder.
    #### Needs content: text written as is, or data dumped as JSON.
    #### Returns the path of the written file.
    def write(content: object) -> Path:
        ## Location of the file in the temporary folder.
        path = tmp_path / "brands.json"
        ## Text of the file.
        text = content if isinstance(content, str) else json.dumps(content)
        path.write_text(text, encoding="utf-8")
        return path

    return write


#### Checks that the repository list loads with 132 brands and unique names.
#### Needs no parameters.
#### Loads the list from resources/ and counts brands and distinct names.
#### Returns nothing.
def test_load_brands_reads_repo_list():
    ## Brands from the repository.
    brands = load_brands()

    assert len(brands) == REPO_BRAND_COUNT
    assert len({brand.brand_name for brand in brands}) == REPO_BRAND_COUNT
    assert all(isinstance(brand, Brand) for brand in brands)


#### Checks that a loaded brand keeps its domains and keywords as tuples, in file order.
#### Needs no parameters.
#### Looks up PayPal in the repository list.
#### Returns nothing.
def test_load_brands_builds_tuples():
    ## PayPal entry of the repository list.
    paypal = next(brand for brand in load_brands() if brand.brand_name == "PayPal")

    assert paypal == Brand("PayPal", ("paypal.com", "paypal.me"), ("paypal", "pay-pal"))


#### Checks that the brand list is read once and kept in the cache.
#### Needs no parameters.
#### Calls load_brands twice and compares identity.
#### Returns nothing.
def test_load_brands_is_cached():
    assert load_brands() is load_brands()


#### Checks that every domain and keyword in the repository list is lowercase, has no
#### trailing dot and is not repeated within its brand.
#### Needs no parameters.
#### Walks every brand of the repository list.
#### Returns nothing.
def test_repo_brands_are_normalized():
    ### Check every brand of the repository list.
    for brand in load_brands():
        ### Check both lists of the brand the same way.
        for values in (brand.official_domains, brand.keywords):
            assert all(value == value.lower() for value in values), brand.brand_name
            assert not any(value.endswith(".") for value in values), brand.brand_name
            assert len(set(values)) == len(values), brand.brand_name


#### Checks that an official domain is a real domain and not a public suffix such as gov.pl.
#### Needs brand_name: brand that owns the domain; domain: one of its official domains.
#### Parses the domain with parse_url and the platform list from core; the domain must have a
#### registrable domain and be equal to it or lie under it.
#### Returns nothing.
@pytest.mark.parametrize(("brand_name", "domain"), REPO_OFFICIAL_DOMAINS)
def test_official_domain_is_not_public_suffix_s_b1(brand_name: str, domain: str):
    ## Decomposed address of the domain's home page.
    target = parse_url(f"https://{domain}/", load_platforms())

    assert target.registrable_domain, brand_name
    assert domain == target.registrable_domain or domain.endswith(
        "." + target.registrable_domain
    ), brand_name


#### Checks that an official domain is not a page on a hosting platform and not itself a
#### private PSL suffix such as myshopify.com.
#### Needs brand_name: brand that owns the domain; domain: one of its official domains.
#### Parses the domain with the platform list from core and asks strata_def_features for the
#### private PSL suffixes at or under the domain; the domain itself must not be among them. A
#### platform's own address from the manual list (wordpress.com) stays allowed.
#### Returns nothing.
@pytest.mark.parametrize(("brand_name", "domain"), REPO_OFFICIAL_DOMAINS)
def test_official_domain_is_not_platform_s_b6(brand_name: str, domain: str):
    assert not parse_url(f"https://{domain}/", load_platforms()).on_platform, brand_name
    assert domain not in private_suffixes_under([domain]), brand_name


#### Checks that the private-suffix check really catches myshopify.com, the domain removed
#### from Shopify.
#### Needs no parameters.
#### Asks strata_def_features for the private PSL suffixes under myshopify.com and confirms
#### Shopify no longer lists it.
#### Returns nothing.
def test_myshopify_is_private_suffix_and_not_official_s_b6():
    ## Shopify entry of the repository list.
    shopify = next(brand for brand in load_brands() if brand.brand_name == "Shopify")

    assert "myshopify.com" in private_suffixes_under(["myshopify.com"])
    assert shopify.official_domains == ("shopify.com",)


#### Checks that the brand fingerprint is the first 12 hex characters of SHA-256 of the
#### bytes of brands.json.
#### Needs no parameters.
#### Hashes the repository file with hashlib and compares.
#### Returns nothing.
def test_brands_fingerprint_is_short_sha256_of_file():
    ## Raw bytes of the repository brands file.
    content = (resources_dir() / "brands.json").read_bytes()

    assert brands_fingerprint() == hashlib.sha256(content).hexdigest()[:12]


#### Checks that the brand list is read from the folder in STRATA_RESOURCES_DIR.
#### Needs write_brands: fixture writing brands.json into a temporary folder.
#### Writes the smallest valid file and loads it.
#### Returns nothing.
def test_load_brands_from_environment_folder(write_brands):
    write_brands(VALID_FILE)

    assert load_brands() == (Brand("Example", ("example.com",), ()),)


#### Checks that a brands file with a wrong layout gives a readable error naming the file.
#### Needs write_brands: fixture writing brands.json into a temporary folder; content: broken
#### file content; message: part of the expected error text.
#### Writes the broken file and loads it.
#### Returns nothing.
@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{not json", "not valid JSON"),
        ([], "expected a JSON object"),
        ({"format_version": 1}, "expected keys"),
        ({**VALID_FILE, "extra": 1}, "expected keys"),
        ({**VALID_FILE, "format_version": 2}, "unsupported format_version 2"),
        ({"format_version": 1, "brands": {}}, "'brands' must be a list"),
        ({"format_version": 1, "brands": ["Example"]}, "must be a JSON object"),
        (
            {"format_version": 1, "brands": [{"brand_name": "A", "official_domains": ["a.com"]}]},
            "brand keys must be",
        ),
        (
            {
                "format_version": 1,
                "brands": [{"brand_name": "", "official_domains": ["a.com"], "keywords": []}],
            },
            "brand_name must be a non-empty string",
        ),
        (
            {
                "format_version": 1,
                "brands": [{"brand_name": "A", "official_domains": [], "keywords": []}],
            },
            "'official_domains' must be a non-empty list",
        ),
        (
            {
                "format_version": 1,
                "brands": [{"brand_name": "A", "official_domains": [""], "keywords": []}],
            },
            "'official_domains' must be a non-empty list",
        ),
        (
            {
                "format_version": 1,
                "brands": [{"brand_name": "A", "official_domains": ["a.com"], "keywords": "a"}],
            },
            "'keywords' must be a list",
        ),
        (
            {"format_version": 1, "brands": VALID_FILE["brands"] * 2},
            "duplicate brand_name 'Example'",
        ),
    ],
)
def test_load_brands_rejects_bad_file(write_brands, content: object, message: str):
    write_brands(content)

    with pytest.raises(ValueError, match=message) as excinfo:
        load_brands()
    assert "brands.json" in str(excinfo.value)
