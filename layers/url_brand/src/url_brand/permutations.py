from collections import defaultdict
from dataclasses import dataclass
from functools import cache

import dnstwist
import idna
from strata_def_core.resources import Brand, load_brands
from strata_def_core.scan_input import parse_target

## Version of dnstwist that generated the table, for artifact_versions of the layer.
DNSTWIST_VERSION = dnstwist.__version__

## dnstwist techniques used to build the table. Left out: *original (the domain itself),
## dictionary and tld-swap (both need word list files) and homoglyph: look-alike characters
## are found by the UTS #39 skeleton (homoglyphs.py) on the official Unicode data, while the
## homoglyph technique of dnstwist gives about 94% of the table and most of its build time.
FUZZERS = (
    "addition",
    "bitsquatting",
    "cyrillic",
    "hyphenation",
    "insertion",
    "omission",
    "plural",
    "repetition",
    "replacement",
    "subdomain",
    "transposition",
    "vowel-swap",
    "various",
)


##### One way a generated domain imitates a brand: which brand, from which of its domains and
##### with which dnstwist technique.
@dataclass(frozen=True)
class PermutationHit:
    ## Display name of the imitated brand, as in brands.json.
    brand_name: str
    ## Registrable domain of the brand (ASCII, lowercase) the permutation was made from.
    official_domain: str
    ## Name of the dnstwist technique that produced the permutation, one of FUZZERS.
    fuzzer: str


#### Builds the table of domains that imitate the official domains of the brands, once per
#### process.
#### Needs the brand list from load_brands() and the platform list used by parse_target.
#### Generates the permutations of every distinct registrable domain of the brands once, turns
#### them into hits for every brand owning that domain, then drops every generated domain the
#### brands really own. Only strings are generated: no DNS, WHOIS or HTTP query is made. The
#### result is cached until build_permutation_table.cache_clear().
#### Returns a dict from a generated domain (lowercase ASCII, punycode for non-ASCII labels,
#### the form of Target.host_ascii) to all its hits, in brand and technique order.
@cache
def build_permutation_table() -> dict[str, tuple[PermutationHit, ...]]:
    ## Brands in file order.
    brands = load_brands()
    ## Suffix of every registrable domain of every brand, keyed by the registrable domain.
    suffixes = {domain: suffix for brand in brands for domain, suffix in _registrable(brand)}
    ## Permutations of every registrable domain, generated once each.
    generated = {domain: _generate(domain, suffix) for domain, suffix in suffixes.items()}
    ## Hits of every generated domain, before the owned domains are dropped.
    hits: defaultdict[str, list[PermutationHit]] = defaultdict(list)
    ### Visit every brand and every registrable domain it owns.
    for brand in brands:
        ### Visit every registrable domain of the brand.
        for domain, _ in _registrable(brand):
            ### Record a hit for every permutation of the domain.
            for fuzzer, permutation in generated[domain]:
                hits[permutation].append(PermutationHit(brand.brand_name, domain, fuzzer))
    ## Domains the brands really own; a permutation of one brand may be the domain of another.
    owned = _owned_domains(brands)
    return {domain: tuple(found) for domain, found in hits.items() if domain not in owned}


#### Lists the distinct registrable domains of a brand with their public suffixes.
#### Needs brand: one brand from the brand list; the platform list used by parse_target.
#### Decomposes "https://<official domain>/" with parse_target for every official domain and
#### keeps the first occurrence of each registrable domain (login.example.com and example.com
#### give the same one).
#### Returns a list of (registrable domain, suffix) pairs in ASCII form, in file order.
def _registrable(brand: Brand) -> list[tuple[str, str]]:
    ## Suffix of every registrable domain found so far, in insertion order.
    found: dict[str, str] = {}
    ### Decompose every official domain of the brand.
    for official in brand.official_domains:
        ## Decomposed address of the official domain.
        target = parse_target(f"https://{official}/")
        found.setdefault(target.registrable_domain, target.suffix)
    return list(found.items())


#### Generates the permutations of one registrable domain with the given dnstwist techniques.
#### Needs domain: registrable domain in ASCII form; suffix: its public suffix from
#### parse_target; techniques: names of dnstwist techniques to run, FUZZERS by default
#### (other names are used by measurements in evaluation/).
#### Takes the name part in Unicode with unicode_name, as dnstwist expects, and sets
#### subdomain, domain and tld of the dnstwist Fuzzer by hand before generating, so dnstwist
#### never splits the domain with its own short suffix list. Runs each technique separately,
#### because one dnstwist run keeps a single technique for a domain produced by several of
#### them.
#### Returns a sorted list of (technique, generated domain) pairs; dnstwist gives the domains
#### in lowercase ASCII with punycode labels, lowercased again here.
def _generate(
    domain: str, suffix: str, techniques: tuple[str, ...] = FUZZERS
) -> list[tuple[str, str]]:
    ## Name part of the registrable domain in Unicode form.
    name = unicode_name(domain, suffix)
    ## dnstwist generator; the domain given to the constructor is replaced below.
    fuzzer = dnstwist.Fuzzer(domain)
    fuzzer.subdomain = ""
    fuzzer.domain = name
    fuzzer.tld = suffix
    ## Generated (technique, domain) pairs of all techniques.
    pairs: set[tuple[str, str]] = set()
    ### Run every technique on its own.
    for technique in techniques:
        fuzzer.generate(fuzzers=[technique])
        pairs.update((technique, found["domain"].lower()) for found in fuzzer.domains)
    return sorted(pairs)


#### Takes the name part of a domain in Unicode form.
#### Needs domain: domain in ASCII form, punycode for non-ASCII labels; suffix: its public
#### suffix, "" when it has none.
#### Removes ".<suffix>" and decodes punycode labels with the idna library (IDNA2008), the
#### same standard parse_url and dnstwist use; a label that is not valid IDNA2008 raises
#### idna.IDNAError.
#### Returns the name in Unicode, e.g. a Cyrillic look-alike of "paypal" for
#### "xn--ypal-43d9g.com" with suffix "com".
def unicode_name(domain: str, suffix: str) -> str:
    return idna.decode(domain.removesuffix(f".{suffix}"))


#### Collects every domain the brands really own, in the form of the table keys.
#### Needs brands: the brand list; the platform list used by parse_target.
#### Decomposes every official domain with parse_target and keeps both its ASCII host and its
#### registrable domain (techniques such as vowel-swap give back the source domain itself).
#### Returns a frozenset of lowercase ASCII domains.
def _owned_domains(brands: tuple[Brand, ...]) -> frozenset[str]:
    ## Decomposed addresses of all official domains.
    targets = [
        parse_target(f"https://{official}/")
        for brand in brands
        for official in brand.official_domains
    ]
    return frozenset(
        domain for target in targets for domain in (target.host_ascii, target.registrable_domain)
    )
