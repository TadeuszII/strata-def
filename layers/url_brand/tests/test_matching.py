from collections.abc import Callable

import pytest
from strata_def_contracts import Target
from strata_def_core.resources import load_brands
from url_brand.layer import CONFIG
from url_brand.matching import (
    BrandMatch,
    Evidence,
    keep_one_per_kind,
    match_score,
    match_target,
)
from url_brand.permutations import PermutationHit
from url_brand.references import BrandReferences

## Reference names and permutation table of the repository brand list.
type BrandData = tuple[BrandReferences, dict[str, tuple[PermutationHit, ...]]]

## Words the earlier system treated as generic look-alike tokens.
GENERIC_WORDS = (
    "account",
    "auth",
    "billing",
    "login",
    "payment",
    "secure",
    "security",
    "support",
    "verify",
    "verification",
)


#### Provides a function that matches an address with the repository brands.
#### Needs make_target: fixture decomposing an address; brand_data: module fixture with the
#### reference names and the permutation table.
#### The returned function decomposes the address and runs match_target with the layer
#### configuration.
#### Returns the function url -> BrandMatch.
@pytest.fixture
def match(
    make_target: Callable[[str], Target], brand_data: BrandData
) -> Callable[[str], BrandMatch]:
    ## Reference names and the permutation table.
    references, table = brand_data

    #### Matches one address.
    #### Needs url: absolute http(s) address.
    #### Returns the BrandMatch.
    def run(url: str) -> BrandMatch:
        return match_target(make_target(url), CONFIG, references, table)

    return run


#### Lists the (code, brand) pairs of a match.
#### Needs result: outcome of match_target.
#### Reads the kept evidence in order.
#### Returns the list of pairs.
def _kinds(result: BrandMatch) -> list[tuple[str, str]]:
    return [(evidence.code, evidence.brand) for evidence in result.evidence]


#### Checks that a digit in place of a letter is found as a homoglyph, also under a
#### multi-label suffix.
#### Needs match: fixture matching an address; url: the address; brand: expected brand.
#### Returns nothing.
@pytest.mark.parametrize(
    ("url", "brand"),
    [
        ("https://paypa1.co.uk/", "PayPal"),
        ("https://paypa1.com.pl/", "PayPal"),
        ("https://allegr0.com.pl/", "Allegro"),
    ],
)
def test_digit_lookalike_is_homoglyph_s_b1(
    match: Callable[[str], BrandMatch], url: str, brand: str
):
    ## Outcome for the look-alike address.
    result = match(url)

    assert _kinds(result) == [("homoglyph", brand)]
    assert match_score(result) == 90.0


#### Checks that ordinary words one letter away from a short brand give no evidence.
#### Needs match: fixture matching an address; url: the address.
#### Returns nothing.
@pytest.mark.parametrize(
    "url", ["https://easy.com/", "https://beta.com/", "https://wine.com/", "https://song.com/"]
)
def test_word_near_short_brand_scores_zero_s_b2(match: Callable[[str], BrandMatch], url: str):
    ## Outcome for the ordinary word.
    result = match(url)

    assert result.evidence == ()
    assert match_score(result) == 0.0


#### Checks that a table hit made from a short brand name gives no evidence.
#### Needs match: fixture matching an address; brand_data: reference names and table.
#### Confirms song.com is in the table as a variant of sony.com, then matches it.
#### Returns nothing.
def test_permutation_of_short_brand_gives_no_evidence_s_b2(
    match: Callable[[str], BrandMatch], brand_data: BrandData
):
    ## Permutation table of the repository brands.
    table = brand_data[1]

    assert PermutationHit("Sony", "sony.com", "replacement") in table["song.com"]
    assert match("https://song.com/").evidence == ()


#### Checks that a domain matching one brand in two ways gives one domain reason with the
#### highest points, not a sum.
#### Needs match: fixture matching an address.
#### microsofft.com is a repetition variant in the table (80) and is similar to
#### "microsoft" (70); paypall.com is both an addition and a repetition variant.
#### Returns nothing.
def test_same_brand_counted_once_s_b3(match: Callable[[str], BrandMatch]):
    ## Outcome for the doubled letter of Microsoft.
    microsoft = match("https://microsofft.com/")
    ## Outcome for the doubled letter of PayPal.
    paypal = match("https://paypall.com/")

    ## Evidence of the Microsoft brand.
    microsoft_evidence = [e for e in microsoft.evidence if e.brand == "Microsoft"]
    assert len(microsoft_evidence) == 1
    assert microsoft_evidence[0].rule == "typosquat_permutation"
    assert microsoft_evidence[0].method == "repetition"
    assert match_score(microsoft) == 80.0
    assert _kinds(paypal) == [("typosquat", "PayPal")]
    assert match_score(paypal) == 80.0


#### Checks that a brand name inside a longer word is not matched as a substring.
#### Needs match: fixture matching an address; url: the address.
#### Returns nothing.
@pytest.mark.parametrize(
    "url", ["https://officedepot.com/", "https://targetedads.com/", "https://bookingsystem.pl/"]
)
def test_brand_inside_word_scores_zero_s_b4(match: Callable[[str], BrandMatch], url: str):
    assert match(url).evidence == ()


#### Checks that official domains and their subdomains give no evidence and are flagged.
#### Needs match: fixture matching an address; url: the address.
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        "https://login.microsoftonline.com/",
        "https://www.paypal.com/",
        "https://www.paypal.com./",
        "https://mobywatel.gov.pl/",
    ],
)
def test_official_domain_scores_zero_s_b5(match: Callable[[str], BrandMatch], url: str):
    ## Outcome for the official address.
    result = match(url)

    assert result.official_domain is True
    assert result.evidence == ()


#### Checks that an official domain written in the subdomain is in_subdomain evidence that
#### names that domain.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_official_domain_in_subdomain_s_b5(match: Callable[[str], BrandMatch]):
    ## Outcome for paypal.com in front of another domain.
    result = match("https://paypal.com.evil.net/")

    assert result.official_domain is False
    assert _kinds(result) == [("in_subdomain", "PayPal")]
    assert result.evidence[0].official == "paypal.com"
    assert result.evidence[0].matched == "paypal.com"
    assert result.evidence[0].points == 70


#### Checks brand evidence on platforms: a brand in the user's label counts, the platform
#### alone does not, and a platform owned by a brand is never official.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_platform_pages_s_b6(match: Callable[[str], BrandMatch]):
    ## Outcome for a PayPal label on Shopify.
    shopify_page = match("https://paypal-login.myshopify.com/")
    ## Outcome for a plain label on Shopify.
    plain_page = match("https://evil.myshopify.com/")
    ## Outcome for the platform name used in another domain.
    platform_name = match("https://myshopify-login.com/")
    ## Outcome for a PayPal path on Google Sites.
    google_sites = match("https://sites.google.com/view/paypal-login")

    assert _kinds(shopify_page) == [("in_domain", "PayPal")]
    assert plain_page.evidence == ()
    assert _kinds(platform_name) == [("in_domain", "Shopify")]
    assert google_sites.official_domain is False
    assert _kinds(google_sites) == [("in_path", "PayPal")]
    assert match_score(google_sites) == 30.0


#### Checks short brand names: a digit look-alike is a homoglyph, a long keyword joined from
#### tokens has full points and the short name alone has the short points.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_short_brand_dhl_s_b7(match: Callable[[str], BrandMatch]):
    ## Outcome for "1" in place of "l".
    lookalike = match("https://dh1-parcel.com/")
    ## Outcome for the keyword "dhlparcel" written with a hyphen.
    keyword = match("https://dhl-parcel.com/")
    ## Outcome for the short name alone.
    short = match("https://dhl-express.com/")

    assert _kinds(lookalike) == [("homoglyph", "DHL")]
    assert _kinds(keyword) == [("in_domain", "DHL")]
    assert keyword.evidence[0].points == 60
    assert keyword.evidence[0].matched == "dhl-parcel"
    assert _kinds(short) == [("in_domain", "DHL")]
    assert short.evidence[0].points == 30
    assert short.evidence[0].short is True


#### Checks that a capital I in place of "l" gives no evidence.
#### Needs match: fixture matching an address.
#### The host is lowercased (dhi.com, the way the browser shows it), "i" and "l" are not
#### confusable in confusables.txt, and DHL is a short name, so the permutation table is not
#### used; the capital-I trick works only in the text of a link, which the address layer
#### never sees.
#### Returns nothing.
def test_capital_i_lookalike_scores_zero_s_b7(match: Callable[[str], BrandMatch]):
    assert match("https://dhI.com/").evidence == ()


#### Checks look-alike letters: "rn" for "m" and Cyrillic letters for Latin ones.
#### Needs match: fixture matching an address; url: the address; brand: expected brand.
#### Returns nothing.
@pytest.mark.parametrize(
    ("url", "brand"),
    [
        ("https://rnicrosoft.com/", "Microsoft"),
        ("https://\u0440\u0430ypal.com/", "PayPal"),
    ],
)
def test_lookalike_letters_are_homoglyph_s_b8(
    match: Callable[[str], BrandMatch], url: str, brand: str
):
    ## Outcome for the look-alike address.
    result = match(url)

    assert result.evidence[0].code == "homoglyph"
    assert result.evidence[0].brand == brand


#### Checks that swapped letters are a typosquat found by the transposition technique.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_swapped_letters_are_typosquat_s_b9(match: Callable[[str], BrandMatch]):
    ## Outcome for the swapped letters.
    result = match("https://payapl.com/")

    assert _kinds(result) == [("typosquat", "PayPal")]
    assert result.evidence[0].method == "transposition"


#### Checks that a long one-word name is matched approximately, with its measures.
#### Needs match: fixture matching an address; brand_data: reference names and table.
#### "netfqix" is one replacement away from "netflix" ("q" is not next to "l" on the
#### keyboard), so dnstwist does not generate it.
#### Returns nothing.
def test_similar_long_name_is_typosquat_by_similarity(
    match: Callable[[str], BrandMatch], brand_data: BrandData
):
    ## Outcome for the misspelled name.
    result = match("https://netfqix.com/")

    assert "netfqix.com" not in brand_data[1]
    assert _kinds(result) == [("typosquat", "Netflix")]
    assert result.evidence[0].method == "similarity"
    assert result.evidence[0].distance == 1
    assert result.evidence[0].similarity == pytest.approx(0.8571)
    assert result.best_similarity == pytest.approx(0.8571)
    assert result.damerau_distance == 1


#### Checks that a brand before "@" is in_userinfo evidence with the matched text.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_brand_in_userinfo(match: Callable[[str], BrandMatch]):
    ## Outcome for the userinfo trick.
    result = match("https://paypal.com@evil.com/")

    assert _kinds(result) == [("in_userinfo", "PayPal")]
    assert result.evidence[0].matched == "paypal"
    assert result.evidence[0].points == 80


#### Checks that short ordinary words that are brand names give at most the short points.
#### Needs match: fixture matching an address; url: the address.
#### Returns nothing.
@pytest.mark.parametrize("url", ["https://zoom-photo.pl/", "https://live-stream.com/"])
def test_short_generic_word_gets_short_points(match: Callable[[str], BrandMatch], url: str):
    ## Outcome for the short word.
    result = match(url)

    assert result.evidence
    assert all(e.short and e.points == CONFIG.points["in_domain_short"] for e in result.evidence)
    assert match_score(result) == 30.0


#### Checks that generic words of the earlier system give no typosquat evidence, in the
#### domain name, the subdomain and the path.
#### Needs match: fixture matching an address; word: one generic word.
#### Returns nothing.
@pytest.mark.parametrize("word", GENERIC_WORDS)
def test_generic_word_is_not_typosquat(match: Callable[[str], BrandMatch], word: str):
    ### Try the word in every part of the address.
    for url in (
        f"https://{word}.com/",
        f"https://{word}-check.com/",
        f"https://{word}.example.com/",
        f"https://example.com/{word}",
    ):
        assert match(url).evidence == (), url


#### Checks that a compound brand keyword matches only exactly: "account" is not a typosquat
#### of X, "x-account" is X in the domain.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_compound_keyword_matches_only_exactly(match: Callable[[str], BrandMatch]):
    assert match("https://account-verify.com/").evidence == ()
    assert _kinds(match("https://x-account.com/")) == [("in_domain", "X")]


#### Checks that a keyword with a hyphen matches the joined tokens and keeps the written
#### form.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_hyphenated_keyword_matches_joined_tokens(match: Callable[[str], BrandMatch]):
    ## Outcome for the Poczta Polska name written with a hyphen.
    result = match("https://poczta-polska-paczka.com/")

    assert _kinds(result) == [("in_domain", "Poczta Polska")]
    assert result.evidence[0].matched == "poczta-polska"
    assert result.evidence[0].points == 60


#### Checks the brand name in the path of an ordinary site.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_brand_in_path(match: Callable[[str], BrandMatch]):
    ## Outcome for a PayPal page on a hacked shop.
    result = match("https://sklep-ania.pl/wp-content/paypal-login.html")

    assert _kinds(result) == [("in_path", "PayPal")]
    assert result.evidence[0].points == 30


#### Checks that an IP host skips the host names and still reads the path.
#### Needs match: fixture matching an address.
#### Returns nothing.
def test_ip_host_reads_path_only(match: Callable[[str], BrandMatch]):
    ## Outcome for the IP address.
    result = match("http://192.0.2.1/paypal/login")

    assert _kinds(result) == [("in_path", "PayPal")]
    assert result.best_similarity == 0.0
    assert result.damerau_distance == -1


#### Checks that no official domain of the brand list gives any evidence.
#### Needs match: fixture matching an address; domain: one official domain.
#### Returns nothing.
@pytest.mark.parametrize(
    "domain", sorted({d for brand in load_brands() for d in brand.official_domains})
)
def test_every_official_domain_scores_zero(match: Callable[[str], BrandMatch], domain: str):
    ## Outcome for the official domain.
    result = match(f"https://{domain}/")

    assert result.official_domain is True
    assert match_score(result) == 0.0


#### Checks that one piece of evidence per brand and code is kept: the highest points, and
#### for equal points the rule earlier in the precedence.
#### Needs no parameters.
#### Returns nothing.
def test_keep_one_per_kind_prefers_points_then_precedence():
    #### Builds a piece of evidence for the test.
    #### Needs rule: rule name; points: points; method: match method.
    #### Returns the Evidence of the brand PayPal in the domain.
    def make(rule: str, points: int, method: str) -> Evidence:
        return Evidence(rule, "PayPal", "paypal.com", "paypal", "domain", points, method, False)

    ## Kept evidence of three typosquats and one in_domain.
    kept = keep_one_per_kind(
        [
            make("typosquat_similarity", 80, "similarity"),
            make("typosquat_permutation", 80, "addition"),
            make("typosquat_permutation", 60, "omission"),
            make("in_domain", 60, "exact"),
        ]
    )

    assert [(e.rule, e.method) for e in kept] == [
        ("typosquat_permutation", "addition"),
        ("in_domain", "exact"),
    ]
