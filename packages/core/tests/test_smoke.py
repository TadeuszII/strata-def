from strata_def_features import PlatformList, parse_url


#### Checks that strata_def_features is available to core and decomposes a URL by the PSL.
#### Needs no parameters; relies on strata-def-features installed as a core dependency.
#### Builds an empty platform list in the documented format_version 1 layout, parses a
#### multi-label-suffix URL and compares the registrable domain.
#### Returns nothing.
def test_features_parse_url_available_from_core():
    ## Platform list with no path or subdomain platforms.
    platforms = PlatformList.from_dict(
        {"format_version": 1, "path_platforms": [], "subdomain_platforms": []}
    )

    ## Parsed target of a look-alike URL under the co.uk suffix.
    target = parse_url("https://paypa1.co.uk/login?session=abc", platforms)

    assert target.registrable_domain == "paypa1.co.uk"
