from url_brand.permutations import PermutationHit, unicode_name
from url_brand.references import BrandReferences, compact

## Reference names and permutation table of the repository brand list.
type BrandData = tuple[BrandReferences, dict[str, tuple[PermutationHit, ...]]]


#### Collects the reference names of one brand.
#### Needs references: prepared brand data; brand: display name of the brand.
#### Returns a dict from compact name to (official domain, single word) pair.
def _names(references: BrandReferences, brand: str) -> dict[str, tuple[str, bool]]:
    return {n.name: (n.official, n.single_word) for n in references.names if n.brand == brand}


#### Checks the compact form: lowercase letters and digits only.
#### Needs no parameters.
#### Returns nothing.
def test_compact_keeps_letters_and_digits():
    assert compact("Poczta-Polska") == "pocztapolska"
    assert compact("pigu.lt") == "pigult"
    assert compact("bitė") == "bitė"
    assert compact("--") == ""


#### Checks the names of a brand: domain names first with their own domain, keywords in
#### compact form with the first domain, compounds marked as not one word.
#### Needs brand_data: prepared brand data.
#### Returns nothing.
def test_brand_names_from_domains_and_keywords(brand_data: BrandData):
    ## Prepared reference names.
    references = brand_data[0]

    assert _names(references, "Outlook") == {
        "outlook": ("outlook.com", True),
        "live": ("live.com", True),
        "hotmail": ("outlook.com", True),
    }
    assert _names(references, "Deutsche Bank") == {
        "deutschebank": ("deutsche-bank.de", False),
    }
    assert _names(references, "Microsoft Online") == {
        "microsoftonline": ("microsoftonline.com", True),
    }


#### Checks that names shorter than min_name_length take no part in matching.
#### Needs brand_data: prepared brand data.
#### Returns nothing.
def test_short_names_are_skipped(brand_data: BrandData):
    ## Every compact reference name.
    names = {n.name for n in brand_data[0].names}

    assert not {"x", "t", "db", "sb", "fb"} & names
    assert "xaccount" in names


#### Checks that official domains are kept as written and as registrable domains.
#### Needs brand_data: prepared brand data.
#### Returns nothing.
def test_official_domains_collected(brand_data: BrandData):
    ## Prepared brand data.
    references = brand_data[0]

    assert {"login.microsoftonline.com", "microsoftonline.com", "t.me"} <= (
        references.official_domains
    )
    assert references.brand_domains["PayPal"] == ("paypal.com", "paypal.me")
    assert references.domain_names["mobywatel.gov.pl"] == "mobywatel"


#### Checks that punycode names are decoded with IDNA2008.
#### Needs no parameters.
#### Returns nothing.
def test_unicode_name_decodes_punycode():
    assert unicode_name("xn--ypal-43d9g.com", "com") == "\u0440\u0430ypal"
    assert unicode_name("mobywatel.gov.pl", "gov.pl") == "mobywatel"
