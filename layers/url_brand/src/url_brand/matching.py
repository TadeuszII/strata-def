import re
from dataclasses import dataclass

from strata_def_contracts import Target

from url_brand.homoglyphs import domain_skeleton
from url_brand.permutations import PermutationHit
from url_brand.references import BrandReferences, ReferenceName, compact
from url_brand.rules import RuleConfig
from url_brand.similarity import damerau_levenshtein_distance, normalized_similarity

## Rules of the evidence, in the order that breaks a tie of equal points. The name of a rule
## is also the key of its points in rules.yaml (with "_short" for a short brand name).
PRECEDENCE = (
    "homoglyph",
    "typosquat_permutation",
    "typosquat_similarity",
    "in_domain",
    "in_userinfo",
    "in_subdomain",
    "in_path",
)

## Rule of an exact match in every part of the address outside the domain name.
PART_RULES = {"subdomain": "in_subdomain", "userinfo": "in_userinfo", "path": "in_path"}

## A run of letters and digits (Unicode): every other character separates tokens.
TOKEN_PATTERN = re.compile(r"[^\W_]+")

## Method of a match by equal text.
EXACT = "exact"

## Method of a match by equal skeletons.
SKELETON = "skeleton"

## Method of a match by approximate comparison.
SIMILARITY = "similarity"


##### A candidate for a brand name: one token or several adjacent tokens of one label,
##### segment or userinfo, joined without the separators.
@dataclass(frozen=True)
class Candidate:
    ## Compact form compared with the reference names: lowercase letters and digits only.
    value: str
    ## The same tokens as written in the address, separators between them included.
    text: str


##### Decomposed parts of the address that the rules read, each as a list of pieces; a piece
##### is a label, a path segment or the whole userinfo.
@dataclass(frozen=True)
class AddressParts:
    ## Labels of the registrable domain without the suffix (Unicode); empty for an IP host and
    ## a page on a platform owned by a brand.
    domain: list[str]
    ## Labels in front of the registrable domain (Unicode); empty in the same cases.
    subdomain: list[str]
    ## The user name before "@", as one piece; empty when absent.
    userinfo: list[str]
    ## Non-empty segments of the path.
    path: list[str]


##### One piece of evidence that the address uses a brand: which brand, where, how and for
##### how many points.
@dataclass(frozen=True)
class Evidence:
    ## Rule that found the evidence, one of PRECEDENCE.
    rule: str
    ## Display name of the brand, as in brands.json.
    brand: str
    ## Official domain (ASCII) of the brand behind the match.
    official: str
    ## Matched text as written in the address.
    matched: str
    ## Part of the address: "domain", "subdomain", "userinfo" or "path".
    part: str
    ## Points of the evidence, 0-100.
    points: int
    ## How the text matched: "exact", "skeleton", "similarity" or a dnstwist technique.
    method: str
    ## Whether the brand name is short (at most short_name_max_length characters).
    short: bool
    ## Damerau-Levenshtein distance of the skeletons for "similarity"; -1 otherwise.
    distance: int = -1
    ## Normalized skeleton similarity, 0-1, for "similarity"; -1.0 otherwise.
    similarity: float = -1.0

    #### Gives the reason code of the evidence without the layer prefix.
    #### Needs the rule of the evidence.
    #### Both typosquat rules share the code "typosquat"; every other rule is its own code.
    #### Returns the code name, e.g. "typosquat" or "in_path".
    @property
    def code(self) -> str:
        return self.rule.split("_", 1)[0] if self.rule.startswith("typosquat") else self.rule


##### Outcome of matching one address with the brands.
@dataclass(frozen=True)
class BrandMatch:
    ## Whether the host is an official domain of a brand (or its subdomain), off a platform.
    official_domain: bool
    ## Kept evidence: one per brand and code, sorted from the highest points.
    evidence: tuple[Evidence, ...]
    ## Highest normalized similarity, 0-1, between the skeletons of the domain name
    ## candidates and the reference names; 0.0 when nothing was compared.
    best_similarity: float
    ## Damerau-Levenshtein distance of the skeletons of that best pair; -1 when none.
    damerau_distance: int


#### Matches an address with the protected brands.
#### Needs target: decomposed address; config: rule configuration; references: prepared
#### brand names and official domains; table: dnstwist permutation table of the brands.
#### Stops with no evidence for an official domain; otherwise splits the address into its
#### parts, collects the evidence of every part, keeps one piece of evidence per brand and
#### code and measures the best similarity of the domain name.
#### Returns the BrandMatch.
def match_target(
    target: Target,
    config: RuleConfig,
    references: BrandReferences,
    table: dict[str, tuple[PermutationHit, ...]],
) -> BrandMatch:
    ### The host belongs to a brand: there is nothing to impersonate.
    if is_official_domain(target, references):
        return BrandMatch(True, (), 0.0, -1)
    ## Parts of the address the rules read.
    parts = split_parts(target, references)
    ## Candidates of the domain name, shared by the name rules and the similarity measure.
    domain_candidates = _candidates(parts.domain, config)
    ## Evidence of every part, before one per brand and code is kept.
    evidence = [
        *_domain_name_evidence(domain_candidates, references, config),
        *_permutation_evidence(target, parts, references, table, config),
        *_subdomain_evidence(target, parts, references, config),
        *_part_evidence(parts.userinfo, "userinfo", references, config),
        *_part_evidence(parts.path, "path", references, config),
    ]
    ## Best similarity of the domain name and its distance.
    best_similarity, distance = _best_similarity(domain_candidates, references)
    return BrandMatch(False, keep_one_per_kind(evidence), best_similarity, distance)


#### Gives the score of a match.
#### Needs match: outcome of match_target.
#### Takes the highest points among the kept evidence, without summing, capped at 100.
#### Returns the score 0.0-100.0; 0.0 without evidence.
def match_score(match: BrandMatch) -> float:
    return float(min(100, max((e.points for e in match.evidence), default=0)))


#### Tells whether the host is an official domain of a brand or its subdomain.
#### Needs target: decomposed address; references: prepared official domains.
#### A page on a platform is never official: anyone can create it, even under a brand's
#### registrable domain (sites.google.com/view/... has registrable domain google.com). For
#### other hosts every ending of the ASCII host, from the whole host down to its last label,
#### is looked up among the official domains; a trailing dot is ignored.
#### Returns True for an official host.
def is_official_domain(target: Target, references: BrandReferences) -> bool:
    ### The page is on a platform: it is never official.
    if target.on_platform:
        return False
    ## Labels of the ASCII host without a trailing dot.
    labels = target.host_ascii.removesuffix(".").lower().split(".")
    return any(".".join(labels[i:]) in references.official_domains for i in range(len(labels)))


#### Splits the address into the parts the rules read.
#### Needs target: decomposed address; references: prepared official domains.
#### Takes the domain name and subdomain labels from _host_labels, the userinfo as one piece
#### and the non-empty path segments.
#### Returns the AddressParts.
def split_parts(target: Target, references: BrandReferences) -> AddressParts:
    ## Labels of the domain name and of the subdomain.
    domain, subdomain = _host_labels(target, references)
    return AddressParts(
        domain=domain,
        subdomain=subdomain,
        userinfo=[target.userinfo] if target.userinfo else [],
        path=[segment for segment in target.path.split("/") if segment],
    )


#### Gives the labels of the domain name and of the subdomain, read from the Unicode host.
#### Needs target: decomposed address; references: prepared official domains.
#### An IP host has no names. On a platform whose registrable domain is an official brand
#### domain (sites.google.com) the host names the platform, not the page: hosting on a
#### platform belongs to url_lexical, not to the brand, so only the userinfo and the path
#### are read. Otherwise the last labels of host_unicode, as many as the registrable domain
#### has, form the registrable domain, and the labels of the suffix are cut from its end;
#### the labels in front of it are the subdomain. A trailing dot is ignored. Punycode is
#### never decoded here: host_unicode already holds the Unicode form.
#### Returns a (domain name labels, subdomain labels) pair; both empty when not read.
def _host_labels(target: Target, references: BrandReferences) -> tuple[list[str], list[str]]:
    ## Whether the host is the platform of a brand.
    platform_of_brand = (
        target.on_platform and target.registrable_domain in references.official_domains
    )
    ### No host names to read: an IP host, a host without a registrable domain or the
    ### platform of a brand.
    if target.is_ip or not target.registrable_domain or platform_of_brand:
        return [], []
    ## Labels of the Unicode host without a trailing dot.
    labels = target.host_unicode.removesuffix(".").split(".")
    ## Number of labels of the registrable domain.
    registrable_count = target.registrable_domain.count(".") + 1
    ## Number of labels of the suffix; 0 when the host has none.
    suffix_count = target.suffix.count(".") + 1 if target.suffix else 0
    ## Labels of the registrable domain.
    registrable = labels[len(labels) - registrable_count :]
    return registrable[: len(registrable) - suffix_count], labels[: len(labels) - registrable_count]


#### Builds the candidates of a list of pieces.
#### Needs pieces: labels, segments or the userinfo; config: rule configuration with
#### max_joined_tokens.
#### Splits every piece into tokens at each character that is not a letter or digit and
#### makes a candidate of every run of 1 to max_joined_tokens adjacent tokens of the same
#### piece; a candidate is always compared whole, never as a substring.
#### Returns the candidates in piece and token order.
def _candidates(pieces: list[str], config: RuleConfig) -> list[Candidate]:
    ## Candidates found so far.
    found: list[Candidate] = []
    ### Read every piece.
    for piece in pieces:
        ## Start and end of every token of the piece.
        spans = [match.span() for match in TOKEN_PATTERN.finditer(piece)]
        ### Start a run at every token.
        for first in range(len(spans)):
            ### End the run after 1 to max_joined_tokens tokens.
            for last in range(first, min(first + config.max_joined_tokens, len(spans))):
                ## The run as written, from its first to its last character.
                text = piece[spans[first][0] : spans[last][1]]
                found.append(Candidate(value=compact(text), text=text))
    return found


#### Collects the evidence of the domain name compared with the reference names.
#### Needs candidates: candidates of the domain name; references: prepared brand names;
#### config: rule configuration.
#### For every candidate and reference name: an equal text is in_domain; else equal
#### skeletons are a homoglyph; else a long one-word name is compared approximately.
#### Returns the list of Evidence, in candidate and name order.
def _domain_name_evidence(
    candidates: list[Candidate], references: BrandReferences, config: RuleConfig
) -> list[Evidence]:
    ## Evidence found so far.
    found: list[Evidence] = []
    ### Compare every candidate.
    for candidate in candidates:
        ## Skeleton of the candidate, computed once.
        skeleton = domain_skeleton(candidate.value)
        ### Compare it with every reference name.
        for reference in references.names:
            ## Evidence of this pair, or None.
            evidence = _compare_domain_name(candidate, skeleton, reference, config)
            ### The pair matched: keep the evidence.
            if evidence is not None:
                found.append(evidence)
    return found


#### Compares one candidate of the domain name with one reference name.
#### Needs candidate: the candidate; skeleton: its domain skeleton; reference: the reference
#### name; config: rule configuration.
#### Checks in order: equal text (in_domain), equal skeletons (homoglyph), then for a name
#### allowed by _compared_approximately a skeleton similarity of at least
#### similarity_threshold (typosquat by similarity).
#### Returns the Evidence, or None when the pair does not match.
def _compare_domain_name(
    candidate: Candidate, skeleton: str, reference: ReferenceName, config: RuleConfig
) -> Evidence | None:
    ### The candidate is the brand name itself.
    if candidate.value == reference.name:
        return _evidence("in_domain", reference, candidate.text, "domain", EXACT, config)
    ### The candidate looks the same as the brand name.
    elif skeleton == reference.skeleton:
        return _evidence("homoglyph", reference, candidate.text, "domain", SKELETON, config)
    ### The name is not compared approximately.
    elif not _compared_approximately(reference, config):
        return None
    ## Edit distance of the two skeletons.
    distance = damerau_levenshtein_distance(skeleton, reference.skeleton)
    ## Distance relative to the longer skeleton.
    similarity = normalized_similarity(distance, skeleton, reference.skeleton)
    ### The candidate is spelled almost like the brand name.
    if similarity >= config.similarity_threshold:
        return _evidence(
            "typosquat_similarity",
            reference,
            candidate.text,
            "domain",
            SIMILARITY,
            config,
            distance=distance,
            similarity=round(similarity, 4),
        )
    return None


#### Tells whether a reference name is compared approximately.
#### Needs reference: the reference name; config: rule configuration.
#### Requires a name that is not short, at least similarity_min_length long and written as
#### one word in the brand list: a compound such as "x-account" matches only exactly through
#### joined tokens, so a plain word ("account") is not one edit away from the brand.
#### Returns True when the approximate comparison applies.
def _compared_approximately(reference: ReferenceName, config: RuleConfig) -> bool:
    return (
        reference.single_word
        and not _is_short(reference.name, config)
        and len(reference.name) >= config.similarity_min_length
    )


#### Collects the evidence of the dnstwist permutation table.
#### Needs target: decomposed address; parts: its parts; references: prepared official domain
#### names; table: permutation table; config: rule configuration.
#### Looks up the ASCII host (without a trailing dot) and the registrable domain in the
#### table, only when the domain name is read. A hit made from a short brand name gives no
#### evidence: with 3-4 letters almost every technique (replacement, omission, repetition,
#### plural) gives ordinary words or other real domains (song from sony, via from visa).
#### Returns the list of Evidence, in hit order.
def _permutation_evidence(
    target: Target,
    parts: AddressParts,
    references: BrandReferences,
    table: dict[str, tuple[PermutationHit, ...]],
    config: RuleConfig,
) -> list[Evidence]:
    ### The domain name is not read: the table does not apply.
    if not parts.domain:
        return []
    ## Domains looked up, without repeats.
    keys = dict.fromkeys((target.host_ascii.removesuffix("."), target.registrable_domain))
    ## Domain name as written, the matched text of every hit.
    matched = ".".join(parts.domain)
    return [
        Evidence(
            rule="typosquat_permutation",
            brand=hit.brand_name,
            official=hit.official_domain,
            matched=matched,
            part="domain",
            points=config.points["typosquat_permutation"],
            method=hit.fuzzer,
            short=False,
        )
        for key in keys
        for hit in table.get(key, ())
        if not _is_short(compact(references.domain_names[hit.official_domain]), config)
    ]


#### Collects the evidence of the subdomain.
#### Needs target: decomposed address; parts: its parts; references: prepared names and
#### official domains; config: rule configuration.
#### Matches the subdomain labels like any part outside the domain name; when a whole
#### official domain of the brand is written in the subdomain (paypal.com.evil.net), that
#### domain becomes both the official domain and the matched text of the evidence.
#### Returns the list of Evidence.
def _subdomain_evidence(
    target: Target, parts: AddressParts, references: BrandReferences, config: RuleConfig
) -> list[Evidence]:
    ## Subdomain in ASCII form between dots, so a domain is found only on label borders.
    dotted = f".{target.subdomain.lower()}."
    ## Evidence of the subdomain.
    found = _part_evidence(parts.subdomain, "subdomain", references, config)
    ### Look for an official domain written in the subdomain for every evidence.
    for index, evidence in enumerate(found):
        ## First official domain of the brand written in the subdomain, or None.
        written = next(
            (d for d in references.brand_domains[evidence.brand] if f".{d}." in dotted), None
        )
        ### An official domain is written there: name it in the evidence.
        if written is not None:
            found[index] = _replace_official(evidence, written)
    return found


#### Collects the evidence of a part outside the domain name.
#### Needs pieces: labels, segments or the userinfo; part: "subdomain", "userinfo" or
#### "path"; references: prepared brand names; config: rule configuration.
#### Accepts only an equal text or equal skeletons, never an approximate comparison.
#### Returns the list of Evidence, in candidate and name order.
def _part_evidence(
    pieces: list[str], part: str, references: BrandReferences, config: RuleConfig
) -> list[Evidence]:
    ## Evidence found so far.
    found: list[Evidence] = []
    ### Compare every candidate of the part.
    for candidate in _candidates(pieces, config):
        ## Skeleton of the candidate, computed once.
        skeleton = domain_skeleton(candidate.value)
        ### Compare it with every reference name.
        for reference in references.names:
            ### The candidate is the brand name itself.
            if candidate.value == reference.name:
                found.append(
                    _evidence(PART_RULES[part], reference, candidate.text, part, EXACT, config)
                )
            ### The candidate looks the same as the brand name.
            elif skeleton == reference.skeleton:
                found.append(
                    _evidence(PART_RULES[part], reference, candidate.text, part, SKELETON, config)
                )
    return found


#### Builds one piece of evidence from a reference name.
#### Needs rule: one of PRECEDENCE; reference: the matched reference name; matched: text as
#### written; part: part of the address; method: how it matched; config: rule configuration;
#### distance, similarity: values of an approximate comparison, -1 otherwise.
#### Takes the "<rule>_short" points for a short name of an in_* rule and the rule's own
#### points otherwise (a homoglyph keeps its points whatever the length).
#### Returns the Evidence.
def _evidence(
    rule: str,
    reference: ReferenceName,
    matched: str,
    part: str,
    method: str,
    config: RuleConfig,
    distance: int = -1,
    similarity: float = -1.0,
) -> Evidence:
    ## Whether the brand name is short.
    short = _is_short(reference.name, config)
    ## Key of the points in the configuration.
    points_key = f"{rule}_short" if short and rule.startswith("in_") else rule
    return Evidence(
        rule=rule,
        brand=reference.brand,
        official=reference.official,
        matched=matched,
        part=part,
        points=config.points[points_key],
        method=method,
        short=short,
        distance=distance,
        similarity=similarity,
    )


#### Copies a piece of evidence with an official domain written in the address.
#### Needs evidence: the evidence; written: official domain found in the address.
#### Sets both the official domain and the matched text to that domain.
#### Returns the new Evidence.
def _replace_official(evidence: Evidence, written: str) -> Evidence:
    return Evidence(
        rule=evidence.rule,
        brand=evidence.brand,
        official=written,
        matched=written,
        part=evidence.part,
        points=evidence.points,
        method=evidence.method,
        short=evidence.short,
    )


#### Tells whether a brand name is short.
#### Needs name: compact brand name; config: rule configuration.
#### Compares the length with short_name_max_length.
#### Returns True for a short name.
def _is_short(name: str, config: RuleConfig) -> bool:
    return len(name) <= config.short_name_max_length


#### Keeps one piece of evidence per brand and code, so one signal is counted once.
#### Needs evidence: all evidence found.
#### Sorts by points from the highest and by PRECEDENCE for equal points (stable, so equal
#### evidence keeps the order it was found in) and keeps the first of every (brand, code).
#### Returns the kept evidence in that order.
def keep_one_per_kind(evidence: list[Evidence]) -> tuple[Evidence, ...]:
    ## First evidence of every (brand, code) in sorted order.
    kept: dict[tuple[str, str], Evidence] = {}
    ### Visit the evidence from the strongest.
    for item in sorted(evidence, key=_strength):
        kept.setdefault((item.brand, item.code), item)
    return tuple(kept.values())


#### Gives the sort key of a piece of evidence, the strongest first.
#### Needs evidence: one piece of evidence.
#### Uses minus the points, then the position of the rule in PRECEDENCE.
#### Returns the sort key.
def _strength(evidence: Evidence) -> tuple[int, int]:
    return (-evidence.points, PRECEDENCE.index(evidence.rule))


#### Measures the best similarity of the domain name to the brand names.
#### Needs candidates: candidates of the domain name; references: prepared brand names.
#### Compares the skeleton of every candidate with the skeleton of every reference name by
#### normalized Damerau-Levenshtein similarity and keeps the highest one (the first pair
#### found for a tie).
#### Returns a (similarity 0-1 rounded to 4 places, distance) pair; (0.0, -1) without
#### candidates.
def _best_similarity(candidates: list[Candidate], references: BrandReferences) -> tuple[float, int]:
    ## Best similarity and its distance found so far.
    best, best_distance = 0.0, -1
    ### Compare every candidate.
    for candidate in candidates:
        ## Skeleton of the candidate.
        skeleton = domain_skeleton(candidate.value)
        ### Compare it with every reference name.
        for reference in references.names:
            ## Edit distance of the skeletons.
            distance = damerau_levenshtein_distance(skeleton, reference.skeleton)
            ## Distance relative to the longer skeleton.
            similarity = normalized_similarity(distance, skeleton, reference.skeleton)
            ### The pair is more alike than any before.
            if similarity > best:
                best, best_distance = similarity, distance
    return round(best, 4), best_distance
