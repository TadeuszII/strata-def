import hashlib
import json
from pathlib import Path

import pytest
from strata_def_core.resources import (
    file_fingerprint,
    load_platforms,
    load_shorteners,
    platforms_fingerprint,
    resources_dir,
)
from strata_def_features import parse_url

## Free hosting platforms that are in the private section of the Public Suffix List and need
## no entry in platforms.json.
PSL_PLATFORMS = [
    "pages.dev",
    "vercel.app",
    "web.app",
    "firebaseapp.com",
    "netlify.app",
    "workers.dev",
    "github.io",
    "wixstudio.com",
]


#### Clears the cached lists before and after every test.
#### Needs no parameters.
#### Calls cache_clear on both cached loaders around the test, so a test that points
#### STRATA_RESOURCES_DIR elsewhere does not leak its lists into other tests.
#### Returns nothing (yields once to run the test).
@pytest.fixture(autouse=True)
def _clear_caches():
    load_platforms.cache_clear()
    load_shorteners.cache_clear()
    yield
    load_platforms.cache_clear()
    load_shorteners.cache_clear()


#### Writes a resources folder with given lists into a temporary folder and points
#### STRATA_RESOURCES_DIR to it.
#### Needs tmp_path: pytest's temporary folder; monkeypatch: pytest's environment patcher.
#### Returns a function that takes the file name and its content (any JSON-serializable
#### value, or text written as is) and writes the file.
@pytest.fixture
def write_resource(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRATA_RESOURCES_DIR", str(tmp_path))

    #### Writes one file into the temporary resources folder.
    #### Needs name: file name; content: text written as is, or data dumped as JSON.
    #### Returns the path of the written file.
    def write(name: str, content: object) -> Path:
        ## Location of the file in the temporary folder.
        path = tmp_path / name
        ## Text of the file.
        text = content if isinstance(content, str) else json.dumps(content)
        path.write_text(text, encoding="utf-8")
        return path

    return write


#### Checks that without the environment variable the folder is resources/ in the repo root.
#### Needs monkeypatch: pytest's environment patcher.
#### Removes the variable and compares the folder with the one four levels above this test.
#### Returns nothing.
def test_resources_dir_defaults_to_repo_root(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRATA_RESOURCES_DIR", raising=False)

    ## resources/ folder in the repository root, found from this test file.
    expected = Path(__file__).resolve().parents[3] / "resources"

    assert resources_dir() == expected
    assert (expected / "platforms.json").is_file()


#### Checks that the environment variable decides the folder.
#### Needs tmp_path: pytest's temporary folder; monkeypatch: pytest's environment patcher.
#### Sets the variable and reads the folder.
#### Returns nothing.
def test_resources_dir_uses_environment_variable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRATA_RESOURCES_DIR", str(tmp_path))

    assert resources_dir() == tmp_path


#### Checks that the repository platform list holds the path and subdomain platforms.
#### Needs no parameters.
#### Loads the list from resources/ and parses two platform addresses.
#### Returns nothing.
def test_load_platforms_reads_repo_list():
    ## Platform list from the repository.
    platforms = load_platforms()

    assert parse_url("https://sites.google.com/view/shop", platforms).on_platform
    assert parse_url("https://jan.weebly.com/", platforms).on_platform
    assert not parse_url("https://example.com/", platforms).on_platform


#### Checks that a free hosting platform from the private PSL section gives on_platform
#### without an entry in platforms.json.
#### Needs domain: a platform domain from PSL_PLATFORMS.
#### Parses a user page on that platform with the repository list.
#### Returns nothing.
@pytest.mark.parametrize("domain", PSL_PLATFORMS)
def test_psl_platform_is_on_platform_without_entry(domain: str):
    ## Platform list from the repository.
    platforms = load_platforms()

    assert domain not in platforms.subdomain_platforms
    assert parse_url(f"https://jan.{domain}/", platforms).on_platform


#### Checks that a blog on wordpress.com is a platform page with its own registrable domain.
#### Needs no parameters.
#### Parses a blog address with the repository list.
#### Returns nothing.
def test_wordpress_blog_is_on_platform():
    ## Decomposed address of a blog hosted on WordPress.
    blog = parse_url("https://xyz.wordpress.com/", load_platforms())

    assert blog.on_platform
    assert blog.registrable_domain == "xyz.wordpress.com"


#### Checks that the address of WordPress itself is an ordinary domain, not a platform page.
#### Needs no parameters.
#### Parses the platform home page with the repository list.
#### Returns nothing.
def test_wordpress_home_is_not_on_platform():
    ## Decomposed address of the WordPress home page.
    home = parse_url("https://wordpress.com/", load_platforms())

    assert not home.on_platform
    assert home.registrable_domain == "wordpress.com"


#### Checks that the platform list is read once and kept in the cache.
#### Needs no parameters.
#### Calls load_platforms twice and compares identity.
#### Returns nothing.
def test_load_platforms_is_cached():
    assert load_platforms() is load_platforms()


#### Checks that the platform fingerprint is the fingerprint of the loaded list.
#### Needs no parameters.
#### Compares platforms_fingerprint with PlatformList.fingerprint.
#### Returns nothing.
def test_platforms_fingerprint_matches_list():
    assert platforms_fingerprint() == load_platforms().fingerprint
    assert len(platforms_fingerprint()) == 12


#### Checks that the platform list is read from the folder in STRATA_RESOURCES_DIR.
#### Needs write_resource: fixture writing files into a temporary resources folder.
#### Writes a list with one subdomain platform and parses a page on it.
#### Returns nothing.
def test_load_platforms_from_environment_folder(write_resource):
    write_resource(
        "platforms.json",
        {"format_version": 1, "path_platforms": [], "subdomain_platforms": ["example.org"]},
    )

    assert load_platforms().subdomain_platforms == ("example.org",)
    assert parse_url("https://jan.example.org/", load_platforms()).on_platform


#### Checks that the repository shortener list holds the shorteners in lowercase.
#### Needs no parameters.
#### Loads the list from resources/ and looks up a few names.
#### Returns nothing.
def test_load_shorteners_reads_repo_list():
    ## Shortener list from the repository.
    shorteners = load_shorteners()

    assert isinstance(shorteners, frozenset)
    assert {"bit.ly", "tinyurl.com", "t.co", "t.ly"} <= shorteners
    assert len(shorteners) == 13


#### Checks that the shortener list is read once and kept in the cache.
#### Needs no parameters.
#### Calls load_shorteners twice and compares identity.
#### Returns nothing.
def test_load_shorteners_is_cached():
    assert load_shorteners() is load_shorteners()


#### Checks that shortener names from STRATA_RESOURCES_DIR are lowercased.
#### Needs write_resource: fixture writing files into a temporary resources folder.
#### Writes a list with mixed-case names and loads it.
#### Returns nothing.
def test_load_shorteners_lowercases_names(write_resource):
    write_resource("shorteners.json", {"format_version": 1, "shorteners": ["Bit.LY", "x.io"]})

    assert load_shorteners() == frozenset({"bit.ly", "x.io"})


#### Checks that a shortener file with a wrong layout gives a readable error.
#### Needs write_resource: fixture writing files into a temporary resources folder;
#### content: broken file content; message: part of the expected error text.
#### Writes the broken file and loads it.
#### Returns nothing.
@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{not json", "not valid JSON"),
        (["bit.ly"], "expected a JSON object"),
        ({"format_version": 1}, "expected keys"),
        ({"format_version": 1, "shorteners": [], "extra": 1}, "expected keys"),
        ({"format_version": 2, "shorteners": []}, "unsupported format_version 2"),
        ({"format_version": 1, "shorteners": "bit.ly"}, "list of non-empty strings"),
        ({"format_version": 1, "shorteners": ["bit.ly", ""]}, "list of non-empty strings"),
        ({"format_version": 1, "shorteners": [7]}, "list of non-empty strings"),
    ],
)
def test_load_shorteners_rejects_bad_layout(write_resource, content: object, message: str):
    write_resource("shorteners.json", content)

    with pytest.raises(ValueError, match=message) as excinfo:
        load_shorteners()
    assert "shorteners.json" in str(excinfo.value)


#### Checks that a file fingerprint is the first 12 hex characters of SHA-256 of its bytes.
#### Needs tmp_path: pytest's temporary folder.
#### Writes a file, computes the expected hash with hashlib and compares; a changed file
#### gives a different fingerprint.
#### Returns nothing.
def test_file_fingerprint_is_short_sha256(tmp_path: Path):
    ## Temporary data file.
    path = tmp_path / "data.yaml"
    path.write_bytes(b"points: 15\n")

    assert file_fingerprint(path) == hashlib.sha256(b"points: 15\n").hexdigest()[:12]

    path.write_bytes(b"points: 20\n")
    assert file_fingerprint(path) == hashlib.sha256(b"points: 20\n").hexdigest()[:12]
