from rapidfuzz.distance import DamerauLevenshtein, Jaro, JaroWinkler, Levenshtein

from url_brand.similarity_reference import normalized_similarity

## Names this module offers to the layer; normalized_similarity is shared with the reference.
__all__ = [
    "damerau_levenshtein_distance",
    "jaro_similarity",
    "jaro_winkler_similarity",
    "levenshtein_distance",
    "normalized_similarity",
]


#### Counts the fewest single-character edits that turn one string into another.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Calls RapidFuzz Levenshtein with unit costs for insertion, deletion and substitution.
#### Returns the Levenshtein distance, 0 for equal strings.
def levenshtein_distance(a: str, b: str) -> int:
    return Levenshtein.distance(a, b)


#### Counts the fewest edits that turn one string into another when swapping two adjacent
#### characters also counts as one edit.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Calls RapidFuzz DamerauLevenshtein, the unrestricted version (ca -> abc is 2).
#### Returns the Damerau-Levenshtein distance, 0 for equal strings.
def damerau_levenshtein_distance(a: str, b: str) -> int:
    return DamerauLevenshtein.distance(a, b)


#### Measures how alike two strings are by the characters they share near the same position.
#### Needs a, b: the two strings; any characters, compared as Unicode code points.
#### Calls RapidFuzz Jaro.
#### Returns a float in [0, 1]: 1.0 for equal strings (also two empty ones), 0.0 when nothing
#### matches or exactly one string is empty.
def jaro_similarity(a: str, b: str) -> float:
    return Jaro.similarity(a, b)


#### Measures how alike two strings are, rewarding a common beginning.
#### Needs a, b: the two strings; prefix_weight: bonus per common leading character, from 0
#### to 0.25; max_prefix: most leading characters counted, fixed at 4 by RapidFuzz.
#### Calls RapidFuzz JaroWinkler with prefix_weight; RapidFuzz always counts at most 4 leading
#### characters and adds the bonus only above a Jaro similarity of 0.7, so any other
#### max_prefix raises ValueError instead of silently giving a different measure.
#### Returns a float in [0, 1], never below the Jaro similarity.
def jaro_winkler_similarity(
    a: str, b: str, prefix_weight: float = 0.1, max_prefix: int = 4
) -> float:
    ### RapidFuzz cannot count a prefix of another length: reject.
    if max_prefix != 4:
        raise ValueError(f"max_prefix must be 4 with RapidFuzz, got {max_prefix}")
    return JaroWinkler.similarity(a, b, prefix_weight=prefix_weight)
