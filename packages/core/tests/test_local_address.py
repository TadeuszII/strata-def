import dataclasses

import pytest
from strata_def_contracts import Target
from strata_def_core.local_address import is_local_target
from strata_def_core.resources import load_platforms
from strata_def_features import parse_url


#### Decomposes an address into the contract Target the way the system does.
#### Needs url: absolute http(s) address.
#### Parses it with parse_url and the platform list from core.
#### Returns the Target.
def _target(url: str) -> Target:
    return Target.model_validate(dataclasses.asdict(parse_url(url, load_platforms())))


#### Checks that every local name rule marks the address as local.
#### Needs url: address whose host follows one of the rules (parametrized).
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://LOCALHOST:8080/admin",
        "http://localhost./",
        "http://app.localhost/",
        "http://printer.local/",
        "http://intranet/",
        "http://intranet./",
    ],
)
def test_is_local_target_local_names(url: str):
    assert is_local_target(_target(url)) is True


#### Checks that an address in each local IP range is marked as local.
#### Needs url: address with an IP host from one of the ranges (parametrized).
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        "http://0.0.0.0/",
        "http://127.0.0.1/",
        "http://127.8.9.10/",
        "http://10.1.2.3/",
        "http://172.16.0.1/",
        "http://172.31.255.254/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://[fd12:3456::1]/",
        "http://[fe80::1]:8080/",
    ],
)
def test_is_local_target_local_ip_ranges(url: str):
    assert is_local_target(_target(url)) is True


#### Checks that an IP written in an obfuscated form is judged by the address it means.
#### Needs url: obfuscated form of 127.0.0.1 (parametrized).
#### parse_url normalizes the host, so the loopback range catches it.
#### Returns nothing.
@pytest.mark.parametrize("url", ["http://2130706433/", "http://0x7f.1/"])
def test_is_local_target_obfuscated_loopback(url: str):
    assert is_local_target(_target(url)) is True


#### Checks that a loopback IPv4 address carried inside IPv6 is local.
#### Needs no parameters.
#### Returns nothing.
def test_is_local_target_ipv4_mapped_loopback():
    assert is_local_target(_target("http://[::ffff:127.0.0.1]/")) is True


#### Checks that public addresses and ordinary domains are scanned normally.
#### Needs url: public IP or ordinary domain address (parametrized); "foo.example" has a
#### suffix unknown to the Public Suffix List and still is not local, because its host has
#### a dot.
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        "http://185.23.4.5/",
        "http://172.32.0.1/",
        "https://[2001:4860:4860::8888]/",
        "http://[::ffff:185.23.4.5]/",
        "https://example.com/",
        "https://jan.github.io/",
        "https://foo.example/",
        "https://localhost.example.com/",
    ],
)
def test_is_local_target_public_addresses(url: str):
    assert is_local_target(_target(url)) is False
