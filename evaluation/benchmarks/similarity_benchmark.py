import random
import timeit
from collections.abc import Callable

from strata_def_core.resources import load_brands
from url_brand import similarity, similarity_reference

## Seed of the random generator, so the typo variants are the same on every run.
RANDOM_SEED = 20261201

## Number of typo variants generated for every official domain.
VARIANTS_PER_DOMAIN = 4

## Number of timed runs of each algorithm; the fastest run is reported.
REPEATS = 5

## Look-alike replacements used by phishing domains: a character and what replaces it;
## "\u0430" is the Cyrillic small letter a, written as an escape so it stays visible.
LOOKALIKES = {"o": "0", "l": "1", "i": "l", "e": "3", "a": "\u0430", "m": "rn"}

## A measure under test: takes two strings, returns a distance or a similarity.
type Measure = Callable[[str, str], float]

## Measures compared, by name: (reference implementation, RapidFuzz implementation).
MEASURES: dict[str, tuple[Measure, Measure]] = {
    "Levenshtein": (similarity_reference.levenshtein_distance, similarity.levenshtein_distance),
    "Damerau-Levenshtein": (
        similarity_reference.damerau_levenshtein_distance,
        similarity.damerau_levenshtein_distance,
    ),
    "Jaro": (similarity_reference.jaro_similarity, similarity.jaro_similarity),
    "Jaro-Winkler": (
        similarity_reference.jaro_winkler_similarity,
        similarity.jaro_winkler_similarity,
    ),
}


#### Makes one typo variant of a domain, the kind seen in phishing addresses.
#### Needs domain: an official domain; rng: random generator choosing the typo.
#### Picks one of: swapping two adjacent characters, dropping a character, doubling a
#### character, or replacing a character with a look-alike (when the domain has one).
#### Returns the changed domain; it may equal the original when the swapped characters match.
def make_typo(domain: str, rng: random.Random) -> str:
    ## Position where the typo happens; the last position is left out so a swap has a pair.
    pos = rng.randrange(len(domain) - 1)
    ## Kind of typo to make.
    kind = rng.choice(["swap", "drop", "double", "lookalike"])
    ## Positions of characters that have a look-alike.
    lookalike_positions = [i for i, char in enumerate(domain) if char in LOOKALIKES]
    ### Swap two adjacent characters.
    if kind == "swap":
        return domain[:pos] + domain[pos + 1] + domain[pos] + domain[pos + 2 :]
    ### Drop one character.
    elif kind == "drop":
        return domain[:pos] + domain[pos + 1 :]
    ### Double one character, or fall through to it when no look-alike exists.
    elif kind == "double" or not lookalike_positions:
        return domain[:pos] + domain[pos] + domain[pos:]
    ### Replace one character with its look-alike.
    else:
        pos = rng.choice(lookalike_positions)
        return domain[:pos] + LOOKALIKES[domain[pos]] + domain[pos + 1 :]


#### Builds the string pairs timed by the benchmark.
#### Needs no parameters; reads the brand list from core and uses RANDOM_SEED.
#### Pairs every official domain of every brand with VARIANTS_PER_DOMAIN typo variants.
#### Returns a list of (official domain, variant) pairs.
def build_pairs() -> list[tuple[str, str]]:
    ## Generator with a fixed seed.
    rng = random.Random(RANDOM_SEED)
    return [
        (domain, make_typo(domain, rng))
        for brand in load_brands()
        for domain in brand.official_domains
        for _ in range(VARIANTS_PER_DOMAIN)
    ]


#### Measures how long one implementation takes on all pairs.
#### Needs measure: the function under test; pairs: the string pairs.
#### Runs the function on every pair REPEATS times with timeit and keeps the fastest run,
#### the one least disturbed by other work on the machine.
#### Returns the time of one pass over all pairs, in seconds.
def time_measure(measure: Measure, pairs: list[tuple[str, str]]) -> float:
    #### Runs the measure once on every pair.
    #### Needs no parameters; uses measure and pairs from the enclosing function.
    #### Returns nothing.
    def run_all() -> None:
        ### Visit every pair.
        for a, b in pairs:
            measure(a, b)

    return min(timeit.repeat(run_all, number=1, repeat=REPEATS))


#### Times every measure in both implementations and prints a table.
#### Needs no parameters.
#### Builds the pairs, times each implementation and prints, per algorithm, the time per pass
#### of the reference code and of RapidFuzz in milliseconds and how many times RapidFuzz is
#### faster.
#### Returns nothing.
def main() -> None:
    ## String pairs timed by every measure.
    pairs = build_pairs()
    print(f"{len(pairs)} pairs (official domain vs typo variant), best of {REPEATS} runs\n")
    print(f"{'Algorithm':<22}{'Reference [ms]':>16}{'RapidFuzz [ms]':>16}{'Speed-up':>11}")
    ### Time every measure.
    for name, (reference, rapidfuzz) in MEASURES.items():
        ## Time of one pass of the reference implementation, in seconds.
        reference_time = time_measure(reference, pairs)
        ## Time of one pass of the RapidFuzz implementation, in seconds.
        rapidfuzz_time = time_measure(rapidfuzz, pairs)
        # Times are printed in milliseconds.
        print(
            f"{name:<22}{reference_time * 1000:>16.2f}{rapidfuzz_time * 1000:>16.2f}"
            f"{reference_time / rapidfuzz_time:>10.1f}x"
        )


### Run the benchmark when the file is started as a script.
if __name__ == "__main__":
    main()
