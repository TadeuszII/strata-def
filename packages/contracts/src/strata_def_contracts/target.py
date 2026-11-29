from typing import Annotated, Literal

from pydantic import Field

from strata_def_contracts.common import ContractModel


##### Address decomposed by strata_def_features.parse_url; fields match its Target dataclass
##### in name and order. Missing text fields are "" (never None).
class Target(ContractModel):
    ## Full address as requested: userinfo, query and fragment kept, host normalized.
    url: str
    ## Address without userinfo, query and fragment; the only field sent to third parties.
    url_redacted: str
    ## URL scheme, "http" or "https".
    scheme: Literal["http", "https"]
    ## Whether the address contains a "user@" part before the host.
    has_userinfo: bool
    ## User name from the userinfo part, never the password; "" when absent.
    userinfo: str
    ## Whether a backslash appears before "?" or "#" (browsers treat it as "/").
    has_backslash: bool
    ## Host in Unicode form.
    host_unicode: str
    ## Host in ASCII (punycode) form.
    host_ascii: str
    ## Labels in front of the registrable domain; "" when absent.
    subdomain: str
    ## Registrable domain by the Public Suffix List; "" for IP addresses.
    registrable_domain: str
    ## Public suffix of the host; "" for IP addresses.
    suffix: str
    ## Explicit port 1-65535, or None when the address has no port.
    port: Annotated[int, Field(ge=1, le=65535)] | None
    ## Path part of the address.
    path: str
    ## Whether the host is an IP address.
    is_ip: bool
    ## Whether the IP address was written in an obfuscated form (e.g. a single integer).
    ip_obfuscated: bool
    ## Whether the host contains internationalized (non-ASCII) labels.
    is_idn: bool
    ## Whether the site is on a platform where anyone can create a page.
    on_platform: bool
