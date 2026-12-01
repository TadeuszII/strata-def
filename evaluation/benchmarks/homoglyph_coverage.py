from collections import Counter
from dataclasses import dataclass

from strata_def_core.resources import load_brands
from url_brand.homoglyphs import domain_skeleton
from url_brand.permutations import _generate, _registrable
from url_brand.similarity import damerau_levenshtein_distance, normalized_similarity

## The only dnstwist technique measured here.
HOMOGLYPH = ("homoglyph",)

## Largest Damerau-Levenshtein distance between two skeletons still counted as a match.
MAX_SKELETON_DISTANCE = 1

## Number of uncovered domains printed as examples.
EXAMPLE_COUNT = 15

## Lowest normalized skeleton similarities counted in the tables, from the strictest.
SIMILARITY_THRESHOLDS = (0.95, 0.90, 0.85, 0.80, 0.75)

## Groups of brand name lengths (name without the suffix, in characters): label, shortest
## and longest length in the group.
LENGTH_GROUPS = (("<= 5", 0, 5), ("6-9", 6, 9), (">= 10", 10, 10**6))


##### Result of comparing one generated domain with the brand domain it was made from.
##### Holds the domain, its owners, the brand name length and both skeleton measures.
@dataclass(frozen=True)
class Measurement:
    ## Generated domain in ASCII form.
    generated: str
    ## Name part of the generated domain in Unicode.
    name: str
    ## Names of the brands owning the source domain, joined with ", ".
    brands: str
    ## Length of the source domain name without the suffix, in characters.
    brand_length: int
    ## Rule that detects the name: "skeleton", "distance" or "none".
    rule: str
    ## Normalized Damerau-Levenshtein similarity of the two skeletons, 0.0 to 1.0.
    similarity: float


#### Collects every distinct registrable domain of the brands with its suffix and owners.
#### Needs no parameters; reads the brand list from core.
#### Walks the brands in file order and merges brands that share a registrable domain.
#### Returns a dict from registrable domain to (suffix, list of brand names).
def registrable_owners() -> dict[str, tuple[str, list[str]]]:
    ## Suffix and owners of every registrable domain found so far.
    owners: dict[str, tuple[str, list[str]]] = {}
    ### Visit every brand.
    for brand in load_brands():
        ### Visit every registrable domain of the brand.
        for domain, suffix in _registrable(brand):
            owners.setdefault(domain, (suffix, []))[1].append(brand.brand_name)
    return owners


#### Takes the name part of a domain in Unicode form.
#### Needs domain: domain in ASCII form, punycode for non-ASCII labels; suffix: its public
#### suffix.
#### Removes ".<suffix>" and decodes punycode labels with the standard library IDNA codec.
#### Returns the name in Unicode.
def unicode_name(domain: str, suffix: str) -> str:
    return domain.removesuffix(f".{suffix}").encode("ascii").decode("idna")


#### Compares a look-alike name with the brand name it was made from, on their skeletons.
#### Needs lookalike: generated name in Unicode; brand_name: name part of the brand domain it
#### was made from.
#### Takes the domain skeletons of both names and their Damerau-Levenshtein distance, picks
#### the rule (equal skeletons first, then a distance of at most MAX_SKELETON_DISTANCE) and
#### normalizes the distance with normalized_similarity.
#### Returns a (rule, similarity) pair: rule "skeleton", "distance" or "none" and the
#### similarity from 0.0 to 1.0.
def compare(lookalike: str, brand_name: str) -> tuple[str, float]:
    ## Skeletons of both names.
    lookalike_skeleton, brand_skeleton = domain_skeleton(lookalike), domain_skeleton(brand_name)
    ## Edits between the skeletons.
    distance = damerau_levenshtein_distance(lookalike_skeleton, brand_skeleton)
    ## Distance turned into a similarity.
    similarity = normalized_similarity(distance, lookalike_skeleton, brand_skeleton)
    ### The skeletons are equal: rule a).
    if distance == 0:
        return "skeleton", similarity
    ### The skeletons differ by at most MAX_SKELETON_DISTANCE edits: rule b).
    elif distance <= MAX_SKELETON_DISTANCE:
        return "distance", similarity
    ### Neither rule detects the name.
    else:
        return "none", similarity


#### Measures every domain of the dnstwist homoglyph technique against its source domain.
#### Needs no parameters; reads the brand list and the confusables data from core.
#### Generates the homoglyph permutations of every registrable domain once and compares the
#### name of each with the name of its source domain.
#### Returns the list of Measurement, in source domain order.
def collect_measurements() -> list[Measurement]:
    ## Measurements collected so far.
    measurements: list[Measurement] = []
    ### Visit every registrable domain of the brands.
    for source, (suffix, brands) in registrable_owners().items():
        ## Name part of the source domain in Unicode.
        brand_name = unicode_name(source, suffix)
        ### Measure every homoglyph permutation of the domain.
        for _, generated in _generate(source, suffix, HOMOGLYPH):
            ## Name part of the generated domain in Unicode.
            name = unicode_name(generated, suffix)
            ## Rule and similarity of the name.
            rule, similarity = compare(name, brand_name)
            measurements.append(
                Measurement(generated, name, ", ".join(brands), len(brand_name), rule, similarity)
            )
    return measurements


#### Prints the counts of rules a) and b) and the first uncovered examples.
#### Needs measurements: all measurements.
#### Counts the rules and prints each with its share of all domains.
#### Returns nothing.
def print_rules(measurements: list[Measurement]) -> None:
    ## Number of domains per rule.
    counts = Counter(m.rule for m in measurements)
    ## Number of measured domains.
    total = len(measurements)
    print(f"homoglyph domains: {total}")
    print(f"a) equal skeleton: {counts['skeleton']} ({counts['skeleton'] / total:.2%})")
    ## Domains detected by rule a) or b).
    covered = counts["skeleton"] + counts["distance"]
    print(
        f"a) or b) skeleton distance <= {MAX_SKELETON_DISTANCE}: {covered} ({covered / total:.2%})"
    )
    print(f"neither: {counts['none']} ({counts['none'] / total:.2%})")
    ### Print the first uncovered examples.
    for m in [m for m in measurements if m.rule == "none"][:EXAMPLE_COUNT]:
        print(f"  {m.generated}  {m.name!r}  ({m.brands})")


#### Prints how many domains reach each similarity threshold.
#### Needs title: heading of the table; measurements: the domains counted in the table.
#### Counts, for every threshold in SIMILARITY_THRESHOLDS, the domains with a similarity at
#### least that high and prints the count with its share of the domains in the table.
#### Returns nothing.
def print_similarity_table(title: str, measurements: list[Measurement]) -> None:
    ## Number of domains in the table.
    total = len(measurements)
    print(f"\n{title}: {total} domains")
    ### Print one row per threshold.
    for threshold in SIMILARITY_THRESHOLDS:
        ## Domains whose skeleton similarity reaches the threshold.
        reached = sum(1 for m in measurements if m.similarity >= threshold)
        ## Share of the domains in the table, 0.0 when the table is empty.
        share = reached / total if total else 0.0
        print(f"  similarity >= {threshold:.2f}: {reached:7} ({share:.2%})")


#### Measures how many domains of the dnstwist homoglyph technique the skeleton detects.
#### Needs no parameters; reads the brand list and the confusables data from core.
#### Collects the measurements and prints the rule counts, the similarity table of all
#### domains and one similarity table per group of brand name lengths.
#### Returns nothing.
def main() -> None:
    ## Measurements of all homoglyph domains.
    measurements = collect_measurements()
    print_rules(measurements)
    print_similarity_table("normalized skeleton similarity, all", measurements)
    ### Print one table per group of brand name lengths.
    for label, shortest, longest in LENGTH_GROUPS:
        print_similarity_table(
            f"brand name length {label}",
            [m for m in measurements if shortest <= m.brand_length <= longest],
        )


### Run the measurement when the file is executed as a script.
if __name__ == "__main__":
    main()
