from dataclasses import dataclass
from functools import cache

from strata_def_core.resources import Brand, load_brands
from strata_def_core.scan_input import parse_target

from url_brand.homoglyphs import domain_skeleton
from url_brand.permutations import unicode_name


##### One name that points to a brand in an address: a keyword of the brand or the name part
##### of one of its official domains, prepared once for matching.
@dataclass(frozen=True)
class ReferenceName:
    ## Display name of the brand, as in brands.json.
    brand: str
    ## Official registrable domain (ASCII) the name comes from; for a keyword the first
    ## registrable domain of the brand.
    official: str
    ## Name in compact form: lowercase, only letters and digits ("pocztapolska").
    name: str
    ## Domain skeleton of the compact name (UTS #39, lowercase).
    skeleton: str
    ## Whether the name is written as one word in brands.json, without any separator
    ## ("paypal" yes, "x-account" or "deutsche-bank" no).
    single_word: bool


##### Everything the matching rules need from the brand list, built once per process.
@dataclass(frozen=True)
class BrandReferences:
    ## Reference names of all brands, in brand order; at least min_name_length characters.
    names: tuple[ReferenceName, ...]
    ## Official domains of all brands in ASCII form, as written and as registrable domains.
    official_domains: frozenset[str]
    ## Name part (Unicode) of every official registrable domain, keyed by that domain in
    ## ASCII form.
    domain_names: dict[str, str]
    ## Official domains of every brand in ASCII form, as written in brands.json, keyed by the
    ## brand name.
    brand_domains: dict[str, tuple[str, ...]]


#### Builds the reference names and official domains of the brand list, once per process.
#### Needs min_name_length: shortest compact name, in characters, kept as a reference name;
#### the brand list from load_brands() and the platform list used by parse_target.
#### Walks the brands in file order and collects their reference names; also collects the
#### official domains (per brand and all together) and the name part of every official
#### registrable domain. The result is
#### cached until load_references.cache_clear().
#### Returns the BrandReferences.
@cache
def load_references(min_name_length: int) -> BrandReferences:
    ## Brands in file order.
    brands = load_brands()
    ## Name part of every official registrable domain.
    domain_names: dict[str, str] = {}
    ## Official domains in ASCII form, as written and as registrable domains.
    official_domains: set[str] = set()
    ## Official domains of every brand as written, in ASCII form.
    brand_domains: dict[str, tuple[str, ...]] = {}
    ## Reference names of all brands.
    names: list[ReferenceName] = []
    ### Collect the data of every brand.
    for brand in brands:
        ## Registrable domains of the brand with their names, in file order.
        registrable = _registrable_names(brand)
        brand_domains[brand.brand_name] = tuple(
            parse_target(f"https://{domain}/").host_ascii for domain in brand.official_domains
        )
        domain_names.update(registrable)
        official_domains.update(registrable)
        official_domains.update(brand_domains[brand.brand_name])
        names.extend(_brand_names(brand, registrable, min_name_length))
    return BrandReferences(
        names=tuple(names),
        official_domains=frozenset(official_domains),
        domain_names=domain_names,
        brand_domains=brand_domains,
    )


#### Lists the registrable domains of a brand with the name part of each.
#### Needs brand: one brand of the list; the platform list used by parse_target.
#### Decomposes "https://<official domain>/" with parse_target for every official domain,
#### keeps the first occurrence of each registrable domain and takes its name part in
#### Unicode with unicode_name (login.microsoftonline.com gives "microsoftonline").
#### Returns a dict from registrable domain (ASCII) to its name part, in file order.
def _registrable_names(brand: Brand) -> dict[str, str]:
    ## Name part of every registrable domain found so far.
    found: dict[str, str] = {}
    ### Decompose every official domain of the brand.
    for official in brand.official_domains:
        ## Decomposed address of the official domain.
        target = parse_target(f"https://{official}/")
        found.setdefault(
            target.registrable_domain, unicode_name(target.registrable_domain, target.suffix)
        )
    return found


#### Builds the reference names of one brand.
#### Needs brand: one brand of the list; registrable: its registrable domains with their
#### name parts, from _registrable_names; min_name_length: shortest compact name kept.
#### Takes the domain names first and the keywords after them, so a name that is both keeps
#### the domain it comes from as official; every name is turned into its compact form, and a
#### compact name that is too short or already taken by this brand is skipped.
#### Returns the list of ReferenceName in that order.
def _brand_names(
    brand: Brand, registrable: dict[str, str], min_name_length: int
) -> list[ReferenceName]:
    ## First registrable domain of the brand, the official domain of its keywords.
    first_domain = next(iter(registrable))
    ## (written name, official domain) pairs: domain names first, then keywords.
    sources = [(name, domain) for domain, name in registrable.items()]
    sources += [(keyword.lower(), first_domain) for keyword in brand.keywords]
    ## Compact names of the brand taken so far.
    seen: set[str] = set()
    ## Reference names built so far.
    names: list[ReferenceName] = []
    ### Turn every source into a reference name.
    for written, official in sources:
        ## Written name with every character that is not a letter or digit removed.
        name = compact(written)
        ### The name is too short or already taken: skip it.
        if len(name) < min_name_length or name in seen:
            continue
        seen.add(name)
        names.append(
            ReferenceName(
                brand=brand.brand_name,
                official=official,
                name=name,
                skeleton=domain_skeleton(name),
                single_word=name == written,
            )
        )
    return names


#### Gives the compact form of a text, the form candidates are compared in.
#### Needs text: any string.
#### Lowercases the text and keeps only its letters and digits (Unicode), so "Poczta-Polska"
#### and "pigu.lt" become "pocztapolska" and "pigult".
#### Returns the compact string, "" when the text has no letter or digit.
def compact(text: str) -> str:
    return "".join(char for char in text.lower() if char.isalnum())
