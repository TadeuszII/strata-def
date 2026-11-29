import ipaddress

from strata_def_contracts import Target

## IP ranges the system never scans (SSRF protection): "this network", loopback, private
## networks (RFC 1918), link-local with cloud metadata at 169.254.169.254, IPv6 loopback,
## IPv6 unique local addresses and IPv6 link-local.
LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)

## Host names that always mean the user's own machine.
_LOCALHOST = "localhost"

## Endings of host names that point to the user's machine or local network.
_LOCAL_NAME_ENDINGS = (".localhost", ".local")


#### Tells whether a scan target points to the user's machine or local network.
#### Needs target: address decomposed by parse_url; host_ascii and is_ip are read.
#### Drops one trailing dot of a fully qualified name ("localhost." equals "localhost"),
#### then checks the IP ranges for an IP host and the name rules for any other host. The
#### dot rule looks at the host itself, not at an empty suffix, so a new real top-level
#### domain unknown to the pinned Public Suffix List is not taken for a local name.
#### Returns True when the target is local and must not be scanned.
def is_local_target(target: Target) -> bool:
    ## Host in ASCII form without the trailing dot of a fully qualified name.
    host = target.host_ascii.removesuffix(".")
    ### The host is an IP address: only its range decides.
    if target.is_ip:
        return _is_local_ip(host)
    ### The host is a name: check the local name rules.
    else:
        return _is_local_name(host)


#### Tells whether a host name points to the local machine or network.
#### Needs host: lowercase ASCII host name without a trailing dot.
#### A name is local when it is "localhost", ends with ".localhost" or ".local", or has no
#### dot at all (e.g. "intranet").
#### Returns True for a local name.
def _is_local_name(host: str) -> bool:
    return host == _LOCALHOST or host.endswith(_LOCAL_NAME_ENDINGS) or "." not in host


#### Tells whether an IP host lies in one of the local ranges.
#### Needs host: IPv4 or IPv6 address text, IPv6 with or without square brackets.
#### Removes the brackets and parses the address; an IPv4 address written inside IPv6
#### (::ffff:127.0.0.1) is checked as that IPv4 address, since it reaches the same machine.
#### Returns True when the address is in LOCAL_NETWORKS.
def _is_local_ip(host: str) -> bool:
    ## Parsed address.
    address = ipaddress.ip_address(host.strip("[]"))
    ## IPv4 address carried inside an IPv6 one, or None.
    mapped = getattr(address, "ipv4_mapped", None)
    ### The IPv6 address carries an IPv4 address: check that one instead.
    if mapped is not None:
        address = mapped
    return any(address in network for network in LOCAL_NETWORKS)
