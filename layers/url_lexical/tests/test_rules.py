from collections.abc import Callable

import pytest
from strata_def_contracts import Effect, Target
from url_lexical import rules
from url_lexical.layer import CONFIG
from url_lexical.rules import (
    Rule,
    name_entropy,
    name_part,
    plain_name_labels,
    shannon_entropy,
    subdomain_count,
    tld,
)

## Starting points of every rule, from the rule table of the layer.
STARTING_POINTS = {
    "suspicious_tld": 15,
    "nonstandard_port": 30,
    "long_url": 10,
    "many_subdomains": 15,
    "userinfo": 20,
    "backslash": 20,
    "multiple_slashes": 10,
    "hyphen": 10,
    "keyword": 15,
    "high_entropy": 20,
    "ip_host": 25,
    "ip_obfuscated": 15,
    "shortener": 20,
    "platform": 10,
    "platform_support_path": 10,
    "long_numeric_token": 10,
    "idn": 25,
}

## For every rule: an address that fires it and the params expected in its reason
## (without "points").
FIRING_CASES = [
    (rules.suspicious_tld, "https://shop.example.xyz/", {"tld": "xyz"}),
    (rules.nonstandard_port, "http://example.com:8080/", {"port": 8080}),
    (
        rules.long_url,
        "https://example.com/" + "a" * 90,
        {"length": 110, "max_length": 100},
    ),
    (rules.many_subdomains, "https://a.b.c.d.example.com/", {"subdomain_count": 4}),
    (
        rules.userinfo,
        "https://www.paypal.com@evil.com/login",
        {"userinfo": "www.paypal.com", "host": "evil.com"},
    ),
    (rules.backslash, "https://evil.com\\@paypal.com/", {"host": "evil.com"}),
    (rules.multiple_slashes, "https://example.com/a//b", {"path": "/a//b"}),
    (rules.hyphen, "https://pay-pal.com/", {"name": "pay-pal"}),
    (rules.keyword, "https://example.com/login", {"keywords": "login", "count": 1}),
    (
        rules.high_entropy,
        "https://login-verify8x2q.com/",
        {"entropy": 3.88, "name": "login-verify8x2q"},
    ),
    (rules.ip_host, "http://192.0.2.1/", {"host": "192.0.2.1"}),
    (rules.ip_obfuscated, "http://3105293317/", {"host": "185.23.4.5"}),
    (rules.shortener, "https://bit.ly/abc", {"domain": "bit.ly"}),
    (rules.platform, "https://jan.github.io/", {"domain": "jan.github.io"}),
    (
        rules.platform_support_path,
        "https://jan.github.io/Help/",
        {"segment": "help"},
    ),
    (rules.long_numeric_token, "https://example.com/1234567890/", {"digits": 10}),
    # The second letter of the Unicode host is the Cyrillic "\u0430", not the Latin "a".
    (
        rules.idn,
        "https://xn--pypal-4ve.com/",
        {"host_ascii": "xn--pypal-4ve.com", "host_unicode": "p\u0430ypal.com"},
    ),
]

## For every rule: an address close to firing it that must not fire it.
NOT_FIRING_CASES = [
    (rules.suspicious_tld, "https://example.com/"),
    (rules.suspicious_tld, "http://192.0.2.1/"),
    (rules.nonstandard_port, "https://example.com/"),
    (rules.nonstandard_port, "http://example.com:443/"),
    (rules.long_url, "https://example.com/" + "a" * 80),
    (rules.many_subdomains, "https://a.b.c.example.com/"),
    (rules.userinfo, "https://medium.com/@jan/post"),
    (rules.userinfo, "https://example.com/?next=a@b.com#c@d"),
    (rules.backslash, "https://example.com/?q=a\\b"),
    (rules.multiple_slashes, "https://example.com/a/b?u=http://x"),
    (rules.hyphen, "https://example.com/a-b"),
    (rules.hyphen, "https://user-name@example.com/?q=a-b"),
    (rules.keyword, "https://example.com/"),
    (rules.high_entropy, "https://abcdefghijk.com/"),
    (rules.high_entropy, "http://192.0.2.1/"),
    (rules.ip_host, "https://example.com/"),
    (rules.ip_obfuscated, "http://192.0.2.1/"),
    (rules.shortener, "https://example.com/bit.ly"),
    (rules.platform, "https://github.io/"),
    (rules.platform_support_path, "https://example.com/support/"),
    (rules.platform_support_path, "https://jan.github.io/supporting/"),
    (rules.long_numeric_token, "https://example.com/123456789/"),
    (rules.long_numeric_token, "https://example.com/a1234567890/"),
    (rules.idn, "https://paypal.com/"),
]


#### Checks that rules.yaml gives every rule its starting points.
#### Needs no parameters.
#### Compares the points read into CONFIG with the rule table.
#### Returns nothing.
def test_config_has_starting_points():
    assert CONFIG.points == STARTING_POINTS


#### Checks that rules.yaml gives the starting thresholds and lists.
#### Needs no parameters.
#### Compares the thresholds and a few list entries read into CONFIG.
#### Returns nothing.
def test_config_has_starting_thresholds_and_lists():
    assert CONFIG.max_url_length == 100
    assert CONFIG.max_subdomain_labels == 3
    assert CONFIG.min_entropy == 3.7
    assert CONFIG.min_random_length == 20
    assert CONFIG.min_numeric_digits == 10
    assert CONFIG.standard_ports == {80, 443}
    assert CONFIG.support_segments == {"help", "contact", "support"}
    assert len(CONFIG.suspicious_tlds) == 14
    assert len(CONFIG.keywords) == 14
    assert "bit.ly" in CONFIG.shorteners


#### Checks that each rule fires on its example address with the expected reason.
#### Needs make_target: fixture decomposing an address; rule: the rule under test; url:
#### address that fires it; params: expected params without points.
#### Runs the rule and compares the hit and its reason.
#### Returns nothing.
@pytest.mark.parametrize(
    ("rule", "url", "params"), FIRING_CASES, ids=[c[0].__name__ for c in FIRING_CASES]
)
def test_rule_fires(
    make_target: Callable[[str], Target], rule: Rule, url: str, params: dict[str, object]
):
    ## Result of the rule.
    hit = rule(make_target(url), CONFIG)

    assert hit is not None
    assert hit.points == CONFIG.points[rule.__name__]
    assert hit.reason.code == f"url_lexical.{rule.__name__}"
    assert hit.reason.effect is Effect.RAISES
    assert hit.reason.params == {**params, "points": hit.points}
    assert hit.reason.text


#### Checks that each rule stays silent on an address close to firing it.
#### Needs make_target: fixture decomposing an address; rule: the rule under test; url:
#### address that must not fire it.
#### Runs the rule and expects None.
#### Returns nothing.
@pytest.mark.parametrize(
    ("rule", "url"),
    NOT_FIRING_CASES,
    ids=[f"{c[0].__name__}-{i}" for i, c in enumerate(NOT_FIRING_CASES)],
)
def test_rule_does_not_fire(make_target: Callable[[str], Target], rule: Rule, url: str):
    assert rule(make_target(url), CONFIG) is None


#### Checks that every rule in the table is registered, in table order.
#### Needs no parameters.
#### Compares the names of RULES with the rule table.
#### Returns nothing.
def test_rules_cover_rule_table():
    assert [rule.__name__ for rule in rules.RULES] == list(STARTING_POINTS)


#### Checks that subdomains are counted without the labels of a multi-label suffix.
#### Needs make_target: fixture decomposing an address.
#### Decomposes a co.uk address with four subdomain labels.
#### Returns nothing.
def test_subdomain_count_ignores_multi_label_suffix(make_target: Callable[[str], Target]):
    ## Target under the co.uk suffix.
    target = make_target("https://a.b.c.d.paypa1.co.uk/")

    assert subdomain_count(target) == 4
    assert rules.many_subdomains(target, CONFIG) is not None


#### Checks the name part and TLD for an ordinary, a platform, an IP and a dotted host.
#### Needs make_target: fixture decomposing an address; url: address; name: expected name
#### part; expected_tld: expected TLD.
#### Decomposes the address and reads both values.
#### Returns nothing.
@pytest.mark.parametrize(
    ("url", "name", "expected_tld"),
    [
        ("https://login.paypa1.co.uk/", "login.paypa1", "uk"),
        ("https://jan.github.io/", "jan", "io"),
        ("https://paypal.com./", "paypal", "com"),
        ("http://192.0.2.1/", "", ""),
    ],
)
def test_name_part_and_tld(
    make_target: Callable[[str], Target], url: str, name: str, expected_tld: str
):
    ## Decomposed address.
    target = make_target(url)

    assert name_part(target) == name
    assert tld(target) == expected_tld


#### Checks the Shannon entropy on texts with known values.
#### Needs no parameters.
#### Compares an empty text, one repeated character and four distinct characters.
#### Returns nothing.
def test_shannon_entropy():
    assert shannon_entropy("") == 0.0
    assert shannon_entropy("aaaa") == 0.0
    assert shannon_entropy("abcd") == 2.0


#### Checks that a high-entropy name of plain letters fires only from 20 characters on.
#### Needs make_target: fixture decomposing an address.
#### Uses one 19-letter and one 20-letter name of distinct letters.
#### Returns nothing.
def test_high_entropy_needs_length_without_digit_or_hyphen(make_target: Callable[[str], Target]):
    assert rules.high_entropy(make_target("https://abcdefghijklmnopqrs.com/"), CONFIG) is None
    assert rules.high_entropy(make_target("https://abcdefghijklmnopqrst.com/"), CONFIG)


#### Checks that a foreign name with a hyphen on a platform fires the hyphen rule, while the
#### platform's own name does not count.
#### Needs make_target: fixture decomposing an address.
#### Decomposes a platform page whose user label has a hyphen.
#### Returns nothing.
def test_hyphen_in_platform_user_label(make_target: Callable[[str], Target]):
    ## Page on a platform whose own domain has no hyphen.
    target = make_target("https://paypal-secure.github.io/")

    ## Hit of the hyphen rule.
    hit = rules.hyphen(target, CONFIG)

    assert hit is not None
    assert hit.reason.params["name"] == "paypal-secure"


#### Checks that the plain labels of the name part leave out punycode labels whole.
#### Needs make_target: fixture decomposing an address; url: address; labels: expected plain
#### labels.
#### Decomposes the address and reads its plain labels.
#### Returns nothing.
@pytest.mark.parametrize(
    ("url", "labels"),
    [
        ("https://xn--pypal-4ve.com/", []),
        ("https://secure-login.xn--pypal-4ve.com/", ["secure-login"]),
        ("https://a.xn--bcher-kva.b.example.com/", ["a", "b", "example"]),
        ("http://192.0.2.1/", []),
    ],
)
def test_plain_name_labels_skip_punycode(
    make_target: Callable[[str], Target], url: str, labels: list[str]
):
    assert plain_name_labels(make_target(url)) == labels


#### Checks that the separator hyphen of a punycode label does not fire the hyphen rule.
#### Needs make_target: fixture decomposing an address.
#### Runs the hyphen rule on a host made only of a punycode label with a hyphen.
#### Returns nothing.
def test_hyphen_skips_punycode_label(make_target: Callable[[str], Target]):
    assert rules.hyphen(make_target("https://xn--pypal-4ve.com/"), CONFIG) is None


#### Checks that a plain label next to a punycode label is still checked for a hyphen.
#### Needs make_target: fixture decomposing an address.
#### Runs the hyphen rule on a plain hyphenated subdomain of a punycode domain.
#### Returns nothing.
def test_hyphen_checks_plain_label_next_to_punycode(make_target: Callable[[str], Target]):
    ## Hit of the hyphen rule.
    hit = rules.hyphen(make_target("https://secure-login.xn--pypal-4ve.com/"), CONFIG)

    assert hit is not None
    assert hit.reason.params["name"] == "secure-login"


#### Checks that the encoded text of a punycode label does not fire the high_entropy rule.
#### Needs make_target: fixture decomposing an address.
#### Uses the punycode form of "zażółćgęśląjaźń", whose encoded label alone has entropy
#### above 3.7 with digits and a hyphen; the plain name is empty, so its entropy is 0.0.
#### Returns nothing.
def test_high_entropy_skips_punycode_label(make_target: Callable[[str], Target]):
    ## Host made only of one punycode label.
    target = make_target("https://xn--zaglja-cxa0mpa5p6q5a80a6ota.com/")

    assert shannon_entropy("xn--zaglja-cxa0mpa5p6q5a80a6ota") > CONFIG.min_entropy
    assert rules.high_entropy(target, CONFIG) is None
    assert name_entropy(target) == 0.0
