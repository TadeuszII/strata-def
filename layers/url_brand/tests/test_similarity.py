import random

import pytest
from url_brand import similarity, similarity_reference

## Both implementations, so every known-value test runs against each of them.
IMPLEMENTATIONS = [
    pytest.param(similarity_reference, id="reference"),
    pytest.param(similarity, id="rapidfuzz"),
]

## Characters of the random strings: letters, digits, hyphen and a few non-ASCII letters,
## including Cyrillic look-alikes of Latin letters.
ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789-ąęółšžėаеоі"

## Number of random string pairs compared between the two implementations.
RANDOM_PAIR_COUNT = 2000

## Seed of the random generator, so the random pairs are the same on every run.
RANDOM_SEED = 20261201

## Longest random string, in characters.
MAX_RANDOM_LENGTH = 15

## Largest allowed difference between two similarities that should be equal.
TOLERANCE = 1e-9


#### Builds the random string pairs used to compare the two implementations.
#### Needs no parameters; uses RANDOM_SEED, RANDOM_PAIR_COUNT, MAX_RANDOM_LENGTH and ALPHABET.
#### Draws each string length from 0 to MAX_RANDOM_LENGTH and each character from ALPHABET;
#### the alphabet is short, so many pairs share characters and exercise the matching logic.
#### Returns a list of RANDOM_PAIR_COUNT (a, b) string pairs.
def _random_pairs() -> list[tuple[str, str]]:
    ## Generator with a fixed seed.
    rng = random.Random(RANDOM_SEED)

    #### Draws one random string.
    #### Needs no parameters; uses rng from the enclosing function.
    #### Picks a length, then that many characters.
    #### Returns the string.
    def draw() -> str:
        return "".join(rng.choices(ALPHABET, k=rng.randint(0, MAX_RANDOM_LENGTH)))

    return [(draw(), draw()) for _ in range(RANDOM_PAIR_COUNT)]


## Random string pairs shared by the agreement tests.
RANDOM_PAIRS = _random_pairs()


#### Checks the Levenshtein distance on known pairs, empty and identical strings.
#### Needs impl: the module under test (reference or RapidFuzz).
#### Compares the results with values computed by hand.
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_levenshtein_known_values(impl):
    assert impl.levenshtein_distance("kitten", "sitting") == 3
    assert impl.levenshtein_distance("payapl", "paypal") == 2
    assert impl.levenshtein_distance("", "") == 0
    assert impl.levenshtein_distance("", "abc") == 3
    assert impl.levenshtein_distance("abc", "") == 3
    assert impl.levenshtein_distance("paypal", "paypal") == 0


#### Checks the Damerau-Levenshtein distance on known pairs, empty and identical strings.
#### Needs impl: the module under test (reference or RapidFuzz).
#### Compares the results with values computed by hand; ca -> abc is 2 only in the
#### unrestricted version (the restricted one gives 3).
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_damerau_levenshtein_known_values(impl):
    assert impl.damerau_levenshtein_distance("ca", "abc") == 2
    assert impl.damerau_levenshtein_distance("kitten", "sitting") == 3
    assert impl.damerau_levenshtein_distance("", "") == 0
    assert impl.damerau_levenshtein_distance("", "abc") == 3
    assert impl.damerau_levenshtein_distance("abc", "") == 3
    assert impl.damerau_levenshtein_distance("paypal", "paypal") == 0


#### Checks that swapping two adjacent letters costs one edit in Damerau-Levenshtein and two
#### in Levenshtein.
#### Needs impl: the module under test (reference or RapidFuzz).
#### Compares both distances for payapl and paypal.
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_damerau_counts_transposition_once_s_b9(impl):
    assert impl.damerau_levenshtein_distance("payapl", "paypal") == 1
    assert impl.levenshtein_distance("payapl", "paypal") == 2


#### Checks Jaro and Jaro-Winkler on the textbook pair, empty and identical strings.
#### Needs impl: the module under test (reference or RapidFuzz).
#### martha / marhta has 6 matches and 1 transposition: Jaro = 0.944..., and with the common
#### prefix "mar" Jaro-Winkler = 0.961...
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_jaro_known_values(impl):
    assert impl.jaro_similarity("martha", "marhta") == pytest.approx(0.944, abs=1e-3)
    assert impl.jaro_winkler_similarity("martha", "marhta") == pytest.approx(0.961, abs=1e-3)
    assert impl.jaro_similarity("", "") == 1.0
    assert impl.jaro_similarity("", "abc") == 0.0
    assert impl.jaro_similarity("abc", "xyz") == 0.0
    assert impl.jaro_similarity("paypal", "paypal") == 1.0
    assert impl.jaro_winkler_similarity("", "") == 1.0
    assert impl.jaro_winkler_similarity("paypal", "paypal") == 1.0


#### Checks normalized_similarity on its edge values.
#### Needs impl: the module under test (reference or RapidFuzz).
#### Two empty strings give 1.0, a full rewrite gives 0.0, and the result is 1 minus the
#### distance over the longer length.
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_normalized_similarity_edges(impl):
    assert impl.normalized_similarity(0, "", "") == 1.0
    assert impl.normalized_similarity(3, "abc", "xyz") == 0.0
    assert impl.normalized_similarity(1, "ab", "abcd") == pytest.approx(0.75)


#### Checks that one edit weighs more in a short brand name than in a long one.
#### Needs impl: the module under test (reference or RapidFuzz).
#### easy / etsy and microsoft / micr0soft are both one substitution apart; relative to the
#### length the short pair must be clearly less similar.
#### Returns nothing.
@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_normalized_similarity_depends_on_length_s_b2(impl):
    ## Similarity of the short pair: 1 - 1/4.
    short = impl.normalized_similarity(impl.levenshtein_distance("easy", "etsy"), "easy", "etsy")
    ## Similarity of the long pair: 1 - 1/9.
    long = impl.normalized_similarity(
        impl.levenshtein_distance("microsoft", "micr0soft"), "microsoft", "micr0soft"
    )

    assert short == pytest.approx(0.75)
    assert long == pytest.approx(8 / 9)
    assert long - short > 0.1


#### Checks that the reference and RapidFuzz edit distances are equal on random pairs.
#### Needs no parameters; uses RANDOM_PAIRS.
#### Computes Levenshtein and Damerau-Levenshtein with both modules for every pair.
#### Returns nothing.
def test_distances_agree_with_rapidfuzz():
    ### Compare every random pair.
    for a, b in RANDOM_PAIRS:
        assert similarity_reference.levenshtein_distance(a, b) == (
            similarity.levenshtein_distance(a, b)
        ), (a, b)
        assert similarity_reference.damerau_levenshtein_distance(a, b) == (
            similarity.damerau_levenshtein_distance(a, b)
        ), (a, b)


#### Checks that the reference and RapidFuzz Jaro and Jaro-Winkler similarities are equal on
#### random pairs, for the default and a non-default prefix weight.
#### Needs prefix_weight: Jaro-Winkler bonus per common leading character, passed to both.
#### Computes both similarities with both modules for every pair and compares them within
#### TOLERANCE.
#### Returns nothing.
@pytest.mark.parametrize("prefix_weight", [0.1, 0.25])
def test_jaro_measures_agree_with_rapidfuzz(prefix_weight: float):
    ### Compare every random pair.
    for a, b in RANDOM_PAIRS:
        assert similarity_reference.jaro_similarity(a, b) == pytest.approx(
            similarity.jaro_similarity(a, b), abs=TOLERANCE
        ), (a, b)
        assert similarity_reference.jaro_winkler_similarity(
            a, b, prefix_weight=prefix_weight
        ) == pytest.approx(
            similarity.jaro_winkler_similarity(a, b, prefix_weight=prefix_weight), abs=TOLERANCE
        ), (a, b)


#### Checks that the random pairs really exercise the prefix bonus of Jaro-Winkler, so the
#### agreement test covers it.
#### Needs no parameters; uses RANDOM_PAIRS.
#### Counts pairs where Jaro-Winkler is above Jaro.
#### Returns nothing.
def test_random_pairs_cover_winkler_bonus():
    ## Number of random pairs where the prefix bonus changes the result.
    boosted = sum(
        similarity_reference.jaro_winkler_similarity(a, b)
        > similarity_reference.jaro_similarity(a, b)
        for a, b in RANDOM_PAIRS
    )

    assert boosted > 0


#### Checks that the RapidFuzz Jaro-Winkler rejects a prefix length it cannot count.
#### Needs no parameters.
#### Calls it with max_prefix 3.
#### Returns nothing.
def test_rapidfuzz_jaro_winkler_rejects_other_max_prefix():
    with pytest.raises(ValueError, match="max_prefix must be 4"):
        similarity.jaro_winkler_similarity("martha", "marhta", max_prefix=3)
