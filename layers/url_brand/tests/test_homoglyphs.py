import pytest
from strata_def_core.resources import load_confusables, load_platforms
from strata_def_core.scan_input import parse_target
from url_brand.homoglyphs import domain_skeleton, skeleton


#### Clears the cached lists before and after every test.
#### Needs no parameters.
#### Calls cache_clear on the confusables and platform loaders around the test, so lists read
#### by other test modules from a temporary folder do not leak into these tests.
#### Returns nothing (yields once to run the test).
@pytest.fixture(autouse=True)
def _clear_caches():
    load_confusables.cache_clear()
    load_platforms.cache_clear()
    yield
    load_confusables.cache_clear()
    load_platforms.cache_clear()


#### Checks that a name written with Cyrillic look-alike letters has the brand skeleton.
#### Needs no parameters.
#### Compares the domain skeletons of "paypal" with Cyrillic er (U+0440) and a (U+0430)
#### and of the Latin "paypal".
#### Returns nothing.
def test_cyrillic_lookalike_has_brand_skeleton_s_b8():
    assert domain_skeleton("\u0440\u0430ypal") == domain_skeleton("paypal")


#### Checks that "rn" in place of "m" gives the brand skeleton.
#### Needs no parameters.
#### Compares the domain skeletons of "rnicrosoft" and "microsoft"; both become "rnicrosoft",
#### because the prototype of "m" is "rn".
#### Returns nothing.
def test_rn_lookalike_has_brand_skeleton_s_b8():
    assert domain_skeleton("rnicrosoft") == domain_skeleton("microsoft")


#### Checks that digits in place of look-alike letters give the brand skeleton.
#### Needs lookalike: name with a digit in place of a letter; brand: the real brand name.
#### Compares the domain skeletons of the two names: digit zero maps to capital "O", which the
#### final lowercasing turns into "o"; digit one maps to small "l".
#### Returns nothing.
@pytest.mark.parametrize(
    ("lookalike", "brand"),
    [("micr0soft", "microsoft"), ("paypa1", "paypal")],
)
def test_digit_lookalike_has_brand_skeleton_s_b8(lookalike: str, brand: str):
    assert domain_skeleton(lookalike) == domain_skeleton(brand)


#### Checks why domain_skeleton lowercases the result of the standard skeleton.
#### Needs no parameters.
#### Compares the UTS #39 skeletons of "micr0soft" and "microsoft": digit zero keeps its
#### capital "O" prototype, so the standard skeletons differ while the domain skeletons match.
#### Returns nothing.
def test_standard_skeleton_keeps_capital_prototype():
    assert skeleton("micr0soft") == "rnicrOsoft"
    assert skeleton("micr0soft") != skeleton("microsoft")
    assert domain_skeleton("micr0soft") == domain_skeleton("microsoft")


#### Checks that domain_skeleton ignores letter case.
#### Needs no parameters.
#### Compares the domain skeletons of a capitalized and a lowercase name; the capital "I"
#### would map to "l" without the lowercasing done first.
#### Returns nothing.
def test_domain_skeleton_ignores_case():
    assert domain_skeleton("PayPal") == domain_skeleton("paypal")
    assert domain_skeleton("Instagram") == domain_skeleton("instagram")


#### Checks that names that only look alike in spelling, not in shape, keep different
#### skeletons.
#### Needs first, second: two different names that are not visually confusable.
#### Compares their domain skeletons.
#### Returns nothing.
@pytest.mark.parametrize(
    ("first", "second"),
    [("easy", "etsy"), ("mobywatel", "mbank")],
)
def test_different_names_keep_different_skeletons(first: str, second: str):
    assert domain_skeleton(first) != domain_skeleton(second)


#### Checks that the skeleton is idempotent for every confusable character.
#### Needs no parameters; reads every source character of load_confusables().
#### Computes the skeleton twice for each character and collects the characters for which the
#### second pass changes the result.
#### Returns nothing.
def test_skeleton_is_idempotent_for_every_source_character():
    ## Source characters whose skeleton changes when computed again.
    unstable = [char for char in load_confusables() if skeleton(skeleton(char)) != skeleton(char)]

    assert unstable == []


#### Checks the skeleton of an internationalized host decomposed by parse_target.
#### Needs no parameters.
#### Decomposes an address with Cyrillic er and a, takes the first label of the Unicode
#### host and compares its domain skeleton with that of "paypal".
#### Returns nothing.
def test_parsed_idn_host_has_brand_skeleton_s_b8():
    ## Decomposed address with the Cyrillic look-alike host.
    target = parse_target("https://\u0440\u0430ypal.com/")
    ## First label of the host in Unicode form.
    label = target.host_unicode.split(".")[0]

    assert domain_skeleton(label) == domain_skeleton("paypal")
