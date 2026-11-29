import asyncio
from collections.abc import Callable

from strata_def_contracts import MAX_REASONS, LayerInput, Role, Status
from strata_def_core.layer_runtime import LayerOutcome
from strata_def_core.resources import (
    file_fingerprint,
    platforms_fingerprint,
    resources_dir,
)
from url_lexical.layer import MANIFEST, RULES_PATH, assess, run
from url_lexical.rules import RULES

## Address that fires eleven rules: suspicious TLD, port, long URL, subdomains, userinfo,
## backslash, repeated slashes, hyphen, keywords, high entropy and a long numeric token.
OVERLOADED_URL = "https://user@a.b.c.d.x9q7-z2kw.tk:8080\\secure//login/12345678901/" + "a" * 60


#### Collects the reason codes of an outcome without the layer prefix.
#### Needs outcome: what assess returned.
#### Strips "url_lexical." from each code.
#### Returns the list of rule names in reason order.
def _codes(outcome: LayerOutcome) -> list[str]:
    return [reason.code.removeprefix("url_lexical.") for reason in outcome.reasons]


#### Checks that the manifest is read from layer.yaml and declares every rule.
#### Needs no parameters.
#### Compares the identity fields and reason codes of MANIFEST with the rules.
#### Returns nothing.
def test_manifest_loads():
    assert MANIFEST.id == "url_lexical"
    assert MANIFEST.latin == "Stratum litterarum"
    assert MANIFEST.role is Role.ASSESSOR
    assert MANIFEST.version == "1.0.0"
    assert MANIFEST.needs == []
    assert MANIFEST.reason_codes == [f"url_lexical.{rule.__name__}" for rule in RULES]


#### Checks that keywords in the query do not raise the score.
#### Needs make_input: fixture building the scan input.
#### Assesses a search address whose query holds two keywords.
#### Returns nothing.
def test_keyword_in_query_does_not_raise_score_s_d4(make_input: Callable[[str], LayerInput]):
    ## Outcome for a search query with keywords.
    outcome = asyncio.run(assess(make_input("https://google.com/search?q=update+account")))

    assert "keyword" not in _codes(outcome)
    assert outcome.score == 0.0
    assert outcome.features["keyword_count"] == 0


#### Checks that keywords in the fragment and the userinfo do not raise the score.
#### Needs make_input: fixture building the scan input.
#### Assesses an address with keywords only after "#" and before "@".
#### Returns nothing.
def test_keyword_in_fragment_or_userinfo_does_not_raise_score(
    make_input: Callable[[str], LayerInput],
):
    ## Outcome for an address with keywords outside the host and the path.
    outcome = asyncio.run(assess(make_input("https://login@example.com/#verify")))

    assert "keyword" not in _codes(outcome)


#### Checks that keywords in the path and in the domain raise the score, with one reason.
#### Needs make_input: fixture building the scan input.
#### Assesses an address with one keyword in the domain and two in the path.
#### Returns nothing.
def test_keyword_in_path_and_domain_raises_score(make_input: Callable[[str], LayerInput]):
    ## Outcome for keywords in the host name and the path.
    outcome = asyncio.run(assess(make_input("https://securebank.com/account/update")))

    ## Keyword reasons of the outcome.
    keyword_reasons = [r for r in outcome.reasons if r.code == "url_lexical.keyword"]

    assert len(keyword_reasons) == 1
    assert keyword_reasons[0].params == {
        "keywords": "account,secure,update",
        "count": 3,
        "points": 45,
    }
    assert outcome.score == 45.0
    assert outcome.features["keyword_count"] == 3


#### Checks that a keyword only in the domain raises the score.
#### Needs make_input: fixture building the scan input.
#### Assesses an address with a keyword in the subdomain and an empty path.
#### Returns nothing.
def test_keyword_in_domain_raises_score(make_input: Callable[[str], LayerInput]):
    ## Outcome for a keyword in the subdomain.
    outcome = asyncio.run(assess(make_input("https://verify.example.com/")))

    assert _codes(outcome) == ["keyword"]
    assert outcome.score == 15.0


#### Checks that "@" in the path is not the userinfo trick.
#### Needs make_input: fixture building the scan input.
#### Assesses a profile address with "@" in the path.
#### Returns nothing.
def test_at_sign_in_path_is_not_userinfo(make_input: Callable[[str], LayerInput]):
    ## Outcome for a profile address.
    outcome = asyncio.run(assess(make_input("https://medium.com/@jan/post")))

    assert "userinfo" not in _codes(outcome)
    assert outcome.score == 0.0


#### Checks that a "user@" part before the host is reported.
#### Needs make_input: fixture building the scan input.
#### Assesses an address that hides evil.com behind a PayPal-like userinfo.
#### Returns nothing.
def test_userinfo_before_host_raises_score(make_input: Callable[[str], LayerInput]):
    ## Outcome for the userinfo trick.
    outcome = asyncio.run(assess(make_input("https://www.paypal.com@evil.com/login")))

    assert "userinfo" in _codes(outcome)
    assert outcome.features["has_userinfo"] is True


#### Checks subdomain counting under a multi-label suffix through the whole layer.
#### Needs make_input: fixture building the scan input.
#### Assesses a co.uk address with four subdomain labels.
#### Returns nothing.
def test_many_subdomains_under_multi_label_suffix(make_input: Callable[[str], LayerInput]):
    ## Outcome for the co.uk address.
    outcome = asyncio.run(assess(make_input("https://a.b.c.d.paypa1.co.uk/")))

    assert outcome.features["subdomain_count"] == 4
    assert outcome.reasons[0].code == "url_lexical.many_subdomains"
    assert outcome.reasons[0].params["subdomain_count"] == 4


#### Checks that a user page on a platform gives the platform reason only.
#### Needs make_input: fixture building the scan input.
#### Assesses a plain GitHub Pages address.
#### Returns nothing.
def test_platform_page_raises_platform_reason(make_input: Callable[[str], LayerInput]):
    ## Outcome for a platform page.
    outcome = asyncio.run(assess(make_input("https://jan.github.io/")))

    assert _codes(outcome) == ["platform"]
    assert outcome.score == 10.0
    assert outcome.features["on_platform"] is True
    assert outcome.features["tld"] == "io"


#### Checks that a foreign name with a hyphen on a platform gives the hyphen reason.
#### Needs make_input: fixture building the scan input.
#### Assesses a platform page whose user label imitates a brand with a hyphen.
#### Returns nothing.
def test_hyphenated_name_on_platform_raises_hyphen(make_input: Callable[[str], LayerInput]):
    ## Outcome for a hyphenated platform page.
    outcome = asyncio.run(assess(make_input("https://paypal-account.github.io/")))

    assert {"platform", "hyphen"} <= set(_codes(outcome))


#### Checks that a punycode host is scored by the idn rule alone, not also as a hyphen or a
#### random name.
#### Needs make_input: fixture building the scan input.
#### Assesses a look-alike host written only in punycode.
#### Returns nothing.
def test_punycode_host_raises_idn_only(make_input: Callable[[str], LayerInput]):
    ## Outcome for the punycode host.
    outcome = asyncio.run(assess(make_input("https://xn--pypal-4ve.com/")))

    assert _codes(outcome) == ["idn"]
    assert outcome.score == 25.0
    assert outcome.features["domain_entropy"] == 0.0
    assert outcome.features["is_idn"] is True


#### Checks that a plain hyphenated label in front of a punycode domain still raises hyphen.
#### Needs make_input: fixture building the scan input.
#### Assesses a hyphenated subdomain of a punycode domain; keywords in it fire as well.
#### Returns nothing.
def test_plain_label_next_to_punycode_raises_hyphen(make_input: Callable[[str], LayerInput]):
    ## Outcome for the mixed host.
    outcome = asyncio.run(assess(make_input("https://secure-login.xn--pypal-4ve.com/")))

    assert {"idn", "hyphen"} <= set(_codes(outcome))
    assert "high_entropy" not in _codes(outcome)
    # Entropy of "secure-login" alone, without the punycode label.
    assert outcome.features["domain_entropy"] == 3.42


#### Checks that a clean address scores 0.0 without reasons.
#### Needs make_input: fixture building the scan input.
#### Assesses https://example.com/.
#### Returns nothing.
def test_clean_url_scores_zero(make_input: Callable[[str], LayerInput]):
    ## Outcome for a clean address.
    outcome = asyncio.run(assess(make_input("https://example.com/")))

    assert outcome.score == 0.0
    assert outcome.reasons == []


#### Checks that the reasons are cut to the contract limit by points and the score to 100.
#### Needs make_input: fixture building the scan input.
#### Assesses an address that fires eleven rules worth 190 points together.
#### Returns nothing.
def test_reasons_limited_to_ten_and_score_capped(make_input: Callable[[str], LayerInput]):
    ## Outcome for the overloaded address.
    outcome = asyncio.run(assess(make_input(OVERLOADED_URL)))
    ## Points of the reasons kept, in order.
    points = [reason.params["points"] for reason in outcome.reasons]

    assert outcome.score == 100.0
    assert len(outcome.reasons) == MAX_REASONS
    assert points == sorted(points, reverse=True)
    # The eleventh rule is one of the 10-point rules, so the smallest kept reason has 10.
    assert min(points) == 10
    assert "keyword" in _codes(outcome)


#### Checks the flat features for an obfuscated IP address.
#### Needs make_input: fixture building the scan input.
#### Assesses a host written as one integer; name-based features are empty.
#### Returns nothing.
def test_features_for_ip_host(make_input: Callable[[str], LayerInput]):
    ## Outcome for an obfuscated IP address.
    outcome = asyncio.run(assess(make_input("http://3105293317/")))

    assert _codes(outcome) == ["ip_host", "ip_obfuscated"]
    assert outcome.score == 40.0
    assert outcome.features == {
        "url_length": len("http://185.23.4.5/"),
        "subdomain_count": 0,
        "domain_entropy": 0.0,
        "keyword_count": 0,
        "is_ip": True,
        "ip_obfuscated": True,
        "is_idn": False,
        "has_userinfo": False,
        "has_backslash": False,
        "on_platform": False,
        "is_shortener": False,
        "nonstandard_port": False,
        "tld": "",
    }


#### Checks the shortener and port features.
#### Needs make_input: fixture building the scan input.
#### Assesses a shortener address with a non-standard port.
#### Returns nothing.
def test_features_for_shortener_with_port(make_input: Callable[[str], LayerInput]):
    ## Outcome for the shortener address.
    outcome = asyncio.run(assess(make_input("https://bit.ly:8443/abc")))

    assert outcome.features["is_shortener"] is True
    assert outcome.features["nonstandard_port"] is True
    assert {"shortener", "nonstandard_port"} <= set(_codes(outcome))


#### Checks that run returns a valid ok result of this layer with the artifact versions.
#### Needs make_input: fixture building the scan input.
#### Runs the layer entry point on an IP address.
#### Returns nothing.
def test_run_returns_ok_result(make_input: Callable[[str], LayerInput]):
    ## Result of the layer.
    result = asyncio.run(run(make_input("http://192.0.2.1/login")))

    assert result is not None
    assert result.status is Status.OK
    assert result.layer_id == "url_lexical"
    assert result.layer_version == MANIFEST.version
    assert result.score == 40.0
    assert result.artifact_versions == {
        "rules": file_fingerprint(RULES_PATH),
        "shorteners": file_fingerprint(resources_dir() / "shorteners.json"),
        "platforms": platforms_fingerprint(),
    }
