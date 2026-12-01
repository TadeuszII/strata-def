import asyncio
from collections.abc import Callable

import pytest
from strata_def_contracts import MAX_FEATURES, MAX_REASONS, LayerInput, Role, Status
from strata_def_core.layer_runtime import LayerOutcome
from strata_def_core.resources import (
    brands_fingerprint,
    confusables_fingerprint,
    file_fingerprint,
    platforms_fingerprint,
)
from url_brand.layer import MANIFEST, RULES_PATH, assess, run
from url_brand.matching import PRECEDENCE
from url_brand.permutations import DNSTWIST_VERSION

## Query and fragment added to every address of the text check; neither may reach a text.
SECRET_QUERY = "token=querysecret"
SECRET_FRAGMENT = "fragmentsecret"

## For every rule: an address that gives it as the first reason.
RULE_ADDRESSES = {
    "homoglyph": "https://paypa1.com/",
    "typosquat_permutation": "https://payapl.com/",
    "typosquat_similarity": "https://netfqix.com/",
    "in_domain": "https://paypal-secure.com/",
    "in_userinfo": "https://secure-paypal-user@evil.com/",
    "in_subdomain": "https://paypal.evil.com/",
    "in_path": "https://example.com/paypal/",
}

## Address naming many brands in the path, more than the contract allows reasons for.
MANY_BRANDS_URL = (
    "https://example.com/paypal/allegro/netflix/spotify/discord/roblox/adobe/booking/github"
    "/gitlab/slack/dropbox"
)


#### Assesses one address with the layer.
#### Needs make_input: fixture building the scan input; url: the address.
#### Runs assess in a fresh event loop.
#### Returns the LayerOutcome.
def _assess(make_input: Callable[[str], LayerInput], url: str) -> LayerOutcome:
    return asyncio.run(assess(make_input(url)))


#### Checks that the manifest is read from layer.yaml and declares every reason code.
#### Needs no parameters.
#### Returns nothing.
def test_manifest_loads():
    assert MANIFEST.id == "url_brand"
    assert MANIFEST.name == "Marka w adresie"
    assert MANIFEST.latin == "Stratum nominis"
    assert MANIFEST.role is Role.ASSESSOR
    assert MANIFEST.version == "2.0.0"
    assert MANIFEST.needs == []
    assert MANIFEST.reason_codes == [
        "url_brand.homoglyph",
        "url_brand.typosquat",
        "url_brand.in_domain",
        "url_brand.in_subdomain",
        "url_brand.in_userinfo",
        "url_brand.in_path",
    ]


#### Checks that every rule gives its reason code with the full params.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data;
#### rule: rule name; url: address giving that rule.
#### Returns nothing.
@pytest.mark.parametrize(("rule", "url"), RULE_ADDRESSES.items())
def test_every_rule_gives_its_reason(
    make_input: Callable[[str], LayerInput], brand_data: object, rule: str, url: str
):
    ## Outcome for the address.
    outcome = _assess(make_input, url)
    ## First reason of the outcome.
    reason = outcome.reasons[0]

    assert reason.code == "url_brand." + rule.removesuffix("_permutation").removesuffix(
        "_similarity"
    )
    assert reason.params["brand"] in {"PayPal", "Netflix"}
    assert {"official", "matched", "part", "method", "points"} <= set(reason.params)
    assert outcome.score == reason.params["points"]


#### Checks that the addresses of the rule checks cover every rule of the matching.
#### Needs no parameters.
#### Returns nothing.
def test_rule_addresses_cover_every_rule():
    assert set(RULE_ADDRESSES) == set(PRECEDENCE)


#### Checks that no reason text holds the userinfo, the query or the fragment, while the
#### params of in_userinfo keep the matched text.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data;
#### url: address giving one rule, with a query and a fragment added.
#### Returns nothing.
@pytest.mark.parametrize("url", RULE_ADDRESSES.values())
def test_reason_text_has_only_redacted_values(
    make_input: Callable[[str], LayerInput], brand_data: object, url: str
):
    ## Scan input of the address with a query and a fragment.
    layer_input = make_input(f"{url}?{SECRET_QUERY}#{SECRET_FRAGMENT}")
    ## Outcome for that input.
    outcome = asyncio.run(assess(layer_input))
    ## Userinfo of the address, "" when absent.
    userinfo = layer_input.target.userinfo

    assert outcome.reasons
    ### Check every reason.
    for reason in outcome.reasons:
        assert SECRET_QUERY not in reason.text
        assert SECRET_FRAGMENT not in reason.text
        ### The address has a userinfo: neither it nor the "@" form may appear.
        if userinfo:
            assert userinfo not in reason.text
            assert f"{userinfo}@" not in reason.text
        ### The reason is in_userinfo: params keep the matched text in full.
        if reason.code == "url_brand.in_userinfo":
            assert reason.params["matched"] == "paypal"
            assert reason.params["part"] == "userinfo"


#### Checks that the userinfo text names the brand but not the userinfo itself.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data.
#### Returns nothing.
def test_userinfo_text_hides_userinfo(make_input: Callable[[str], LayerInput], brand_data: object):
    ## Outcome for the userinfo trick.
    outcome = _assess(make_input, "https://paypal.com@evil.com/")

    assert [r.code for r in outcome.reasons] == ["url_brand.in_userinfo"]
    assert outcome.reasons[0].text == "Brand name of PayPal appears before @ in the address"
    assert outcome.reasons[0].params["matched"] == "paypal"
    assert outcome.features["brand_in_userinfo"] is True


#### Checks the score, the number of reasons and the features for many addresses: score in
#### 0-100, at most MAX_REASONS reasons, at most MAX_FEATURES features and no None value.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data;
#### url: the address.
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        *RULE_ADDRESSES.values(),
        MANY_BRANDS_URL,
        "https://example.com/",
        "https://www.paypal.com/",
        "http://192.0.2.1/paypal/login",
    ],
)
def test_outcome_stays_within_contract_limits(
    make_input: Callable[[str], LayerInput], brand_data: object, url: str
):
    ## Outcome for the address.
    outcome = _assess(make_input, url)

    assert outcome.score is not None
    assert 0.0 <= outcome.score <= 100.0
    assert len(outcome.reasons) <= MAX_REASONS
    assert len(outcome.features) <= MAX_FEATURES
    assert None not in outcome.features.values()


#### Checks that an address naming more brands than the limit keeps MAX_REASONS reasons and
#### scores the highest points, not the sum.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data.
#### Returns nothing.
def test_many_brands_keep_reason_limit(make_input: Callable[[str], LayerInput], brand_data: object):
    ## Outcome for the address with many brands.
    outcome = _assess(make_input, MANY_BRANDS_URL)

    assert len(outcome.reasons) == MAX_REASONS
    assert outcome.score == 30.0


#### Checks the features of a homoglyph address and of an official domain.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data.
#### Returns nothing.
def test_features(make_input: Callable[[str], LayerInput], brand_data: object):
    ## Outcome for a homoglyph of PayPal.
    lookalike = _assess(make_input, "https://paypa1.com/")
    ## Outcome for the official PayPal address.
    official = _assess(make_input, "https://www.paypal.com/")

    assert lookalike.features == {
        "official_domain": False,
        "matched_brand": "PayPal",
        "best_similarity": 1.0,
        "damerau_distance": 0,
        "homoglyph_match": True,
        "permutation_match": False,
        "brand_in_subdomain": False,
        "brand_in_userinfo": False,
        "brand_in_path": False,
        "short_brand_match": False,
    }
    assert official.score == 0.0
    assert official.reasons == []
    assert official.features["official_domain"] is True
    assert official.features["matched_brand"] == ""
    assert official.features["damerau_distance"] == -1


#### Checks that the outcome names the versions of every data file the layer reads.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data.
#### Returns nothing.
def test_artifact_versions(make_input: Callable[[str], LayerInput], brand_data: object):
    ## Outcome for any address.
    outcome = _assess(make_input, "https://example.com/")

    assert outcome.artifact_versions == {
        "brands": brands_fingerprint(),
        "confusables": confusables_fingerprint(),
        "platforms": platforms_fingerprint(),
        "dnstwist": DNSTWIST_VERSION,
        "rules": file_fingerprint(RULES_PATH),
    }


#### Checks that run returns a successful layer result with the score.
#### Needs make_input: fixture building the scan input; brand_data: prepared brand data.
#### Returns nothing.
def test_run_returns_ok_result(make_input: Callable[[str], LayerInput], brand_data: object):
    ## Result of the layer for a homoglyph address.
    result = asyncio.run(run(make_input("https://paypa1.co.uk/")))

    assert result is not None
    assert result.layer_id == "url_brand"
    assert result.status is Status.OK
    assert result.score == 90.0
    assert result.reasons[0].code == "url_brand.homoglyph"
