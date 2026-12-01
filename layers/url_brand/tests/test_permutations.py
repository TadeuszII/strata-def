import json
import socket
from pathlib import Path

import pytest
from strata_def_core.resources import load_brands, load_confusables, load_platforms, resources_dir
from strata_def_core.scan_input import parse_target
from url_brand.permutations import (
    DNSTWIST_VERSION,
    FUZZERS,
    PermutationHit,
    build_permutation_table,
)

## "paypal" fully rewritten by the dnstwist cyrillic technique: Cyrillic er (U+0440), a
## (U+0430), u (U+0443), er, a and palochka (U+04CF) in place of "l".
CYRILLIC_PAYPAL = "\u0440\u0430\u0443\u0440\u0430\u04cf"


#### Clears every cached list and the cached table.
#### Needs no parameters.
#### Calls cache_clear on the brand, confusables and platform loaders and on the table.
#### Returns nothing.
def _clear_all_caches() -> None:
    load_brands.cache_clear()
    load_confusables.cache_clear()
    load_platforms.cache_clear()
    build_permutation_table.cache_clear()


#### Builds the table of the repository brand list once for the whole module.
#### Needs no parameters; reads the repository resources folder.
#### Clears the caches, builds the table and clears the caches again, so tests with a
#### temporary brand list never see it through the cache; the build takes several seconds,
#### so the tests on the repository list share this one table.
#### Returns the table (yields once to run the tests).
@pytest.fixture(scope="module")
def repository_table():
    ### Read the repository list even when the environment points elsewhere.
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("STRATA_RESOURCES_DIR", raising=False)
        _clear_all_caches()
        ## Table of the repository brand list.
        table = build_permutation_table()
        _clear_all_caches()
    yield table


#### Points STRATA_RESOURCES_DIR to a temporary folder with a small brand list.
#### Needs tmp_path: pytest's temporary folder; monkeypatch: pytest's environment patcher.
#### Copies platforms.json from the repository resources, clears the caches before and after
#### the test so neither the real lists leak in nor the small list leaks out.
#### Returns a function that takes a list of (brand name, official domains) pairs and writes
#### brands.json.
@pytest.fixture
def write_brands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ## Raw bytes of the repository platform list.
    platforms = (resources_dir() / "platforms.json").read_bytes()
    (tmp_path / "platforms.json").write_bytes(platforms)
    monkeypatch.setenv("STRATA_RESOURCES_DIR", str(tmp_path))
    _clear_all_caches()

    #### Writes the brands file into the temporary resources folder.
    #### Needs brands: (brand name, official domains) pairs; every brand gets no keywords.
    #### Returns nothing.
    def write(brands: list[tuple[str, list[str]]]) -> None:
        ## Content of the brands file.
        data = {
            "format_version": 1,
            "brands": [
                {"brand_name": name, "official_domains": domains, "keywords": []}
                for name, domains in brands
            ],
        }
        (tmp_path / "brands.json").write_text(json.dumps(data), encoding="utf-8")

    yield write
    _clear_all_caches()


#### Lists the generated domains made from one registrable domain, except by one technique.
#### Needs table: the permutation table; official: registrable domain the permutations come
#### from; skipped: technique whose domains are left out.
#### Returns a sorted list of generated domains with at least one other hit from official.
def _permutations_of(table: dict, official: str, skipped: str) -> list[str]:
    return sorted(
        domain
        for domain, hits in table.items()
        if any(hit.official_domain == official and hit.fuzzer != skipped for hit in hits)
    )


#### Checks that a swap of two adjacent letters finds PayPal.
#### Needs repository_table: the table of the repository brand list.
#### Looks up "payapl.com" in the table.
#### Returns nothing.
def test_transposition_permutation_finds_brand_s_b9(repository_table):
    ## Hits of the swapped domain.
    hits = repository_table["payapl.com"]

    assert PermutationHit("PayPal", "paypal.com", "transposition") in hits


#### Checks that a Cyrillic permutation is keyed by the same punycode as Target.host_ascii.
#### Needs repository_table: the table of the repository brand list.
#### Decomposes the address with the fully Cyrillic "paypal" and looks up its ASCII host.
#### Returns nothing.
def test_cyrillic_permutation_key_matches_host_ascii_s_b8(repository_table):
    ## Decomposed address with the Cyrillic look-alike host.
    target = parse_target(f"https://{CYRILLIC_PAYPAL}.com/")
    ## Hits of the ASCII host in the table, empty when it is missing.
    hits = repository_table.get(target.host_ascii, ())

    assert target.host_ascii.startswith("xn--")
    assert PermutationHit("PayPal", "paypal.com", "cyrillic") in hits


#### Checks that permutations keep a public suffix that dnstwist alone would split wrongly.
#### Needs write_brands: fixture writing a temporary brand list.
#### Builds the table for a brand on bank.waw.pl (waw.pl is a suffix in the Public Suffix
#### List, missing from the short list of dnstwist) and checks that every domain made by a
#### technique other than various, which changes the suffix on purpose, ends with ".waw.pl".
#### Returns nothing.
def test_permutations_keep_psl_suffix_s_b1(write_brands):
    write_brands([("Bank", ["bank.waw.pl"])])

    ## Generated domains of the brand, without the various technique.
    domains = _permutations_of(build_permutation_table(), "bank.waw.pl", "various")

    assert domains
    assert all(domain.endswith(".waw.pl") for domain in domains)


#### Checks that permutations of a real government brand keep the gov.pl suffix.
#### Needs repository_table: the table of the repository brand list.
#### Collects the domains made from mobywatel.gov.pl by techniques other than various.
#### Returns nothing.
def test_permutations_keep_gov_pl_suffix_s_b1(repository_table):
    ## Generated domains of mObywatel, without the various technique.
    domains = _permutations_of(repository_table, "mobywatel.gov.pl", "various")

    assert domains
    assert all(domain.endswith(".gov.pl") for domain in domains)


#### Checks that a domain made by several techniques keeps a hit for each of them.
#### Needs write_brands: fixture writing a temporary brand list.
#### Builds the table for one brand; "0aypal.com" comes from both bitsquatting ("p" xor 64)
#### and replacement (the key next to "p").
#### Returns nothing.
def test_domain_from_several_techniques_keeps_all_hits(write_brands):
    write_brands([("PayPal", ["paypal.com"])])

    ## Techniques recorded for the domain.
    fuzzers = {hit.fuzzer for hit in build_permutation_table()["0aypal.com"]}

    assert {"bitsquatting", "replacement"} <= fuzzers


#### Checks that a domain imitating two brands keeps a hit for each brand and that a domain
#### listed by two brands is generated once.
#### Needs write_brands: fixture writing a temporary brand list.
#### Builds the table for two brands sharing facebook.com and looks up a transposition.
#### Returns nothing.
def test_shared_official_domain_gives_hit_per_brand(write_brands):
    write_brands([("Meta", ["facebook.com"]), ("Facebook", ["facebook.com", "www.facebook.com"])])

    ## Hits of a swapped domain.
    hits = build_permutation_table()["afcebook.com"]

    assert hits == (
        PermutationHit("Meta", "facebook.com", "transposition"),
        PermutationHit("Facebook", "facebook.com", "transposition"),
    )


#### Checks that the table never holds a domain some brand really owns.
#### Needs write_brands: fixture writing a temporary brand list.
#### Builds the table for two brands where the omission of a letter from one official domain
#### gives the official domain of the other.
#### Returns nothing.
def test_table_has_no_official_domain(write_brands):
    write_brands([("Bank", ["mbank.pl"]), ("Other", ["bank.pl"])])

    assert "bank.pl" not in build_permutation_table()
    assert "mbank.pl" not in build_permutation_table()


#### Checks that no key of the real table is an official domain of a real brand.
#### Needs repository_table: the table of the repository brand list.
#### Decomposes every official domain and looks up its ASCII host and registrable domain.
#### Returns nothing.
def test_repository_table_has_no_official_domain(repository_table):
    ## Decomposed addresses of all official domains.
    targets = [
        parse_target(f"https://{domain}/")
        for brand in load_brands()
        for domain in brand.official_domains
    ]

    assert [t.host_ascii for t in targets if t.host_ascii in repository_table] == []
    assert [t.registrable_domain for t in targets if t.registrable_domain in repository_table] == []


#### Checks that every key is lowercase ASCII.
#### Needs repository_table: the table of the repository brand list.
#### Collects the keys that are not ASCII or not lowercase.
#### Returns nothing.
def test_table_keys_are_lowercase_ascii(repository_table):
    ## Keys in a wrong form.
    wrong = [key for key in repository_table if not key.isascii() or key != key.lower()]

    assert wrong == []


#### Checks that building the table makes no network connection.
#### Needs write_brands: fixture writing a temporary brand list; monkeypatch: pytest's
#### attribute patcher.
#### Replaces socket.socket and socket.getaddrinfo with functions that raise and builds the
#### table for two brands; every technique runs, as for the repository list.
#### Returns nothing.
def test_build_permutation_table_makes_no_network_calls(
    write_brands, monkeypatch: pytest.MonkeyPatch
):

    #### Stands in for any network function.
    #### Needs any arguments; ignores them.
    #### Raises AssertionError, so a network call fails the build.
    #### Returns nothing.
    def no_network(*args, **kwargs):
        raise AssertionError("network access during table build")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    write_brands([("PayPal", ["paypal.com"]), ("mObywatel", ["mobywatel.gov.pl"])])

    assert build_permutation_table()


#### Checks that the version for artifact_versions is the pinned dnstwist version.
#### Needs no parameters.
#### Compares DNSTWIST_VERSION with the version pinned in pyproject.toml.
#### Returns nothing.
def test_dnstwist_version_is_pinned():
    assert DNSTWIST_VERSION == "20250130"


#### Checks that the dnstwist homoglyph technique stays out of the table.
#### Needs no parameters.
#### Looks the technique up in FUZZERS; look-alike characters are the job of the UTS #39
#### skeleton in homoglyphs.py.
#### Returns nothing.
def test_homoglyph_technique_is_not_used():
    assert "homoglyph" not in FUZZERS
