import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml
from strata_def_contracts import Effect, Reason, Target

## Prefix of every reason code of this layer.
CODE_PREFIX = "url_lexical."


##### Points and thresholds of the lexical rules, read from rules.yaml, plus the shared list of
##### link shorteners. One instance is built when the layer is imported.
@dataclass(frozen=True)
class RuleConfig:
    ## Points of each rule by rule name; for "keyword" the points of a single keyword.
    points: dict[str, int]
    ## Lowercase TLDs (last label of the suffix) treated as suspicious.
    suspicious_tlds: frozenset[str]
    ## Ports that do not fire the nonstandard_port rule.
    standard_ports: frozenset[int]
    ## Longest full URL, in characters, that does not fire the long_url rule.
    max_url_length: int
    ## Largest number of subdomain labels that does not fire the many_subdomains rule.
    max_subdomain_labels: int
    ## Lowercase keywords searched in the name part and the path, in a fixed order.
    keywords: tuple[str, ...]
    ## Shannon entropy, in bits per character, that the name must exceed for high_entropy.
    min_entropy: float
    ## Name length, in characters, from which a name counts as random-looking by length alone.
    min_random_length: int
    ## Lowercase path segments that mark a support-themed page on a platform.
    support_segments: frozenset[str]
    ## Smallest number of digits in a path segment that fires long_numeric_token.
    min_numeric_digits: int
    ## Lowercase registrable domains of link shorteners.
    shorteners: frozenset[str]


##### One rule that fired: its points and the reason that explains them.
@dataclass(frozen=True)
class Hit:
    ## Points the rule adds to the score.
    points: int
    ## Reason with the code of the rule, concrete values and the points in params.
    reason: Reason


## A lexical rule: reads the target and the configuration, returns a Hit or None.
type Rule = Callable[[Target, RuleConfig], Hit | None]


#### Reads the rule configuration from a YAML file.
#### Needs path: location of rules.yaml; shorteners: lowercase registrable domains of link
#### shorteners (from strata_def_core.resources.load_shorteners).
#### Parses the file with yaml.safe_load and picks the points of every rule and its
#### thresholds and lists; a missing key raises KeyError naming it.
#### Returns the RuleConfig.
def load_config(path: Path, shorteners: frozenset[str]) -> RuleConfig:
    ## Rules section of the file: rule name to its settings.
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return RuleConfig(
        points={name: int(settings["points"]) for name, settings in data.items()},
        suspicious_tlds=frozenset(t.lower() for t in data["suspicious_tld"]["tlds"]),
        standard_ports=frozenset(data["nonstandard_port"]["standard_ports"]),
        max_url_length=data["long_url"]["max_length"],
        max_subdomain_labels=data["many_subdomains"]["max_labels"],
        keywords=tuple(w.lower() for w in data["keyword"]["words"]),
        min_entropy=data["high_entropy"]["min_entropy"],
        min_random_length=data["high_entropy"]["min_length"],
        support_segments=frozenset(s.lower() for s in data["platform_support_path"]["segments"]),
        min_numeric_digits=data["long_numeric_token"]["min_digits"],
        shorteners=shorteners,
    )


#### Builds the Hit of a rule that fired.
#### Needs name: rule name, the reason code without the prefix; points: points of the rule;
#### params: concrete values behind the reason; text: short English sentence.
#### Adds the points to params and marks the reason as raising the risk.
#### Returns the Hit.
def _hit(name: str, points: int, params: dict[str, bool | int | float | str], text: str) -> Hit:
    return Hit(
        points=points,
        reason=Reason(
            code=CODE_PREFIX + name,
            effect=Effect.RAISES,
            params={**params, "points": points},
            text=text,
        ),
    )


#### Gives the name part of the host: subdomain and domain name without the public suffix.
#### Needs target: decomposed address.
#### Drops a trailing dot of the host, then the ".<suffix>" ending; a page on a platform keeps
#### only the user's label (jan.github.io -> "jan"). An IP host has no name.
#### Returns the lowercase name part, "" for an IP host.
def name_part(target: Target) -> str:
    ### The host is an IP address: there is no name to read.
    if target.is_ip:
        return ""
    ## Host without a trailing dot ("paypal.com." is the same host as "paypal.com").
    host = target.host_ascii.removesuffix(".")
    ### The host has a public suffix: cut it off together with its dot.
    if target.suffix:
        return host.removesuffix("." + target.suffix)
    ### The host has no public suffix (e.g. "localhost"): the whole host is the name.
    else:
        return host


#### Gives the top-level domain of the target.
#### Needs target: decomposed address.
#### Takes the last label of the public suffix (co.uk -> "uk", github.io -> "io").
#### Returns the TLD, "" for an IP host or a host without a suffix.
def tld(target: Target) -> str:
    return target.suffix.rsplit(".", 1)[-1]


#### Counts the labels of the subdomain.
#### Needs target: decomposed address.
#### Splits the subdomain on dots; the public suffix and the registrable domain are not part
#### of it, so a multi-label suffix such as co.uk is not counted.
#### Returns the number of labels, 0 when there is no subdomain.
def subdomain_count(target: Target) -> int:
    return len(target.subdomain.split(".")) if target.subdomain else 0


#### Computes the Shannon entropy of a text.
#### Needs text: any string.
#### Sums p * log2(1 / p) over the frequency p of every distinct character; this form of
#### the formula never gives -0.0.
#### Returns bits per character, 0.0 for an empty text.
def shannon_entropy(text: str) -> float:
    ### The text is empty: it carries no information.
    if not text:
        return 0.0
    ## Number of occurrences of each character.
    counts = Counter(text)
    ## Length of the text.
    length = len(text)
    return sum((n / length) * math.log2(length / n) for n in counts.values())


#### Gives the labels of the name part that are written in plain ASCII, without punycode.
#### Needs target: decomposed address.
#### Splits the name part on dots and drops every label starting with "xn--". In a punycode
#### label the prefix and the hyphen before the encoded part are artifacts of the encoding,
#### not characters of the name; cutting only the prefix is not enough ("xn--pypal-4ve" would
#### leave "pypal-4ve" with the separator hyphen), so the whole label is skipped. An IDN host
#### is scored by the idn rule, and homoglyph look-alikes are checked by the url_brand layer.
#### Returns the plain labels in host order; empty for an IP host or a host made only of
#### punycode labels.
def plain_name_labels(target: Target) -> list[str]:
    return [
        label for label in name_part(target).split(".") if label and not label.startswith("xn--")
    ]


#### Computes the entropy of the plain labels of the name part, joined without dots.
#### Needs target: decomposed address.
#### Joins the labels from plain_name_labels (punycode labels skipped) and measures their
#### Shannon entropy.
#### Returns bits per character, 0.0 for an IP host or a host made only of punycode labels.
def name_entropy(target: Target) -> float:
    return shannon_entropy("".join(plain_name_labels(target)))


#### Finds the keywords present in the name part or the path.
#### Needs target: decomposed address; config: rule configuration with the keywords.
#### Looks for each keyword as a substring of the lowercase name part and path; the query,
#### fragment and userinfo are never searched.
#### Returns the keywords found, in configuration order; empty when none.
def found_keywords(target: Target, config: RuleConfig) -> list[str]:
    ## Lowercase text that may hold keywords: name part and path.
    searched = (name_part(target) + " " + target.path).lower()
    return [word for word in config.keywords if word in searched]


#### Splits the path into its non-empty segments.
#### Needs target: decomposed address.
#### Splits the path on "/" and drops empty pieces.
#### Returns the list of segments as written.
def path_segments(target: Target) -> list[str]:
    return [segment for segment in target.path.split("/") if segment]


#### Tells whether the target's registrable domain is a link shortener.
#### Needs target: decomposed address; config: rule configuration with the shorteners.
#### Looks the lowercase registrable domain up in the shortener list.
#### Returns True for a shortener.
def is_shortener(target: Target, config: RuleConfig) -> bool:
    return target.registrable_domain.lower() in config.shorteners


#### Tells whether the address has an explicit port other than the standard ones.
#### Needs target: decomposed address; config: rule configuration with the standard ports.
#### Checks that a port is set and is not on the standard list.
#### Returns True for a non-standard port.
def has_nonstandard_port(target: Target, config: RuleConfig) -> bool:
    return target.port is not None and target.port not in config.standard_ports


#### Rule suspicious_tld: the TLD is on the list of TLDs often used for phishing.
#### Needs target: decomposed address; config: rule configuration.
#### Compares the TLD with the suspicious list; an IP host has no TLD.
#### Returns a Hit with the TLD, or None.
def suspicious_tld(target: Target, config: RuleConfig) -> Hit | None:
    ## TLD of the target, "" for an IP host.
    value = tld(target)
    ### The TLD is on the suspicious list.
    if value in config.suspicious_tlds:
        return _hit(
            "suspicious_tld",
            config.points["suspicious_tld"],
            {"tld": value},
            f"Top-level domain .{value} is often used for phishing",
        )
    return None


#### Rule nonstandard_port: the address names a port other than 80 and 443.
#### Needs target: decomposed address; config: rule configuration.
#### Checks the explicit port against the standard ports.
#### Returns a Hit with the port, or None.
def nonstandard_port(target: Target, config: RuleConfig) -> Hit | None:
    ### The port is set and is not standard.
    if has_nonstandard_port(target, config):
        return _hit(
            "nonstandard_port",
            config.points["nonstandard_port"],
            {"port": target.port},
            f"Address uses non-standard port {target.port}",
        )
    return None


#### Rule long_url: the full address is longer than the limit.
#### Needs target: decomposed address; config: rule configuration.
#### Compares the length of target.url with max_url_length.
#### Returns a Hit with the length and the limit, or None.
def long_url(target: Target, config: RuleConfig) -> Hit | None:
    ## Length of the full address in characters.
    length = len(target.url)
    ### The address is longer than the limit.
    if length > config.max_url_length:
        return _hit(
            "long_url",
            config.points["long_url"],
            {"length": length, "max_length": config.max_url_length},
            f"Address is {length} characters long",
        )
    return None


#### Rule many_subdomains: the host has more subdomain labels than the limit.
#### Needs target: decomposed address; config: rule configuration.
#### Counts the subdomain labels and compares them with max_subdomain_labels.
#### Returns a Hit with the count, or None.
def many_subdomains(target: Target, config: RuleConfig) -> Hit | None:
    ## Number of labels in front of the registrable domain.
    count = subdomain_count(target)
    ### There are more labels than the limit.
    if count > config.max_subdomain_labels:
        return _hit(
            "many_subdomains",
            config.points["many_subdomains"],
            {"subdomain_count": count},
            f"Host has {count} subdomain levels",
        )
    return None


#### Rule userinfo: the address has a "user@" part before the host, which hides the real host
#### (https://www.paypal.com@evil.com opens evil.com).
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.has_userinfo; an "@" in the path or query does not count.
#### Returns a Hit with the user name, or None.
def userinfo(target: Target, config: RuleConfig) -> Hit | None:
    ### The address has a userinfo part.
    if target.has_userinfo:
        return _hit(
            "userinfo",
            config.points["userinfo"],
            {"userinfo": target.userinfo, "host": target.host_ascii},
            f"Text before '@' hides the real host {target.host_ascii}",
        )
    return None


#### Rule backslash: a backslash appears before the query, which browsers read as "/".
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.has_backslash.
#### Returns a Hit, or None.
def backslash(target: Target, config: RuleConfig) -> Hit | None:
    ### The address has a backslash before the query or fragment.
    if target.has_backslash:
        return _hit(
            "backslash",
            config.points["backslash"],
            {"host": target.host_ascii},
            "Address contains a backslash that browsers treat as '/'",
        )
    return None


#### Rule multiple_slashes: the path contains "//".
#### Needs target: decomposed address; config: rule configuration.
#### Searches the path for two slashes in a row.
#### Returns a Hit with the path, or None.
def multiple_slashes(target: Target, config: RuleConfig) -> Hit | None:
    ### The path has two slashes in a row.
    if "//" in target.path:
        return _hit(
            "multiple_slashes",
            config.points["multiple_slashes"],
            {"path": target.path},
            "Path contains repeated slashes",
        )
    return None


#### Rule hyphen: a plain label of the host name contains a hyphen.
#### Needs target: decomposed address; config: rule configuration.
#### Searches the plain labels of the name part, joined with dots, for "-". Punycode labels
#### ("xn--...") are skipped, because their hyphens come from the encoding
#### (secure-login.xn--pypal-4ve.com is checked as "secure-login"); an IP host has no name.
#### Returns a Hit with the checked name, or None.
def hyphen(target: Target, config: RuleConfig) -> Hit | None:
    ## Plain labels of the subdomain and domain name, joined with dots.
    name = ".".join(plain_name_labels(target))
    ### The name contains a hyphen.
    if "-" in name:
        return _hit(
            "hyphen",
            config.points["hyphen"],
            {"name": name},
            f"Host name {name} contains a hyphen",
        )
    return None


#### Rule keyword: words typical of phishing appear in the name part or the path.
#### Needs target: decomposed address; config: rule configuration.
#### Collects the keywords found and gives one reason for all of them; points are the points
#### of one keyword times the number of keywords.
#### Returns a Hit with the comma-separated keywords and their count, or None.
def keyword(target: Target, config: RuleConfig) -> Hit | None:
    ## Keywords present in the name part or path.
    words = found_keywords(target, config)
    ### At least one keyword was found.
    if words:
        return _hit(
            "keyword",
            config.points["keyword"] * len(words),
            {"keywords": ",".join(words), "count": len(words)},
            f"Address contains suspicious words: {', '.join(words)}",
        )
    return None


#### Rule high_entropy: the plain part of the host name looks random.
#### Needs target: decomposed address; config: rule configuration.
#### Joins the plain labels of the name part without dots, skipping punycode labels
#### ("xn--...") whose encoded text is not the name itself, then requires entropy above
#### min_entropy and a random structure: a digit, a hyphen or a length of at least
#### min_random_length.
#### Returns a Hit with the entropy rounded to 2 places, or None.
def high_entropy(target: Target, config: RuleConfig) -> Hit | None:
    ## Plain labels of the name part joined without dots.
    name = "".join(plain_name_labels(target))
    ## Entropy of that name in bits per character.
    entropy = shannon_entropy(name)
    ## Whether the name has a structure typical of generated names.
    random_structure = (
        any(c.isdigit() for c in name) or "-" in name or len(name) >= config.min_random_length
    )
    ### The name is both varied and shaped like a generated one.
    if entropy > config.min_entropy and random_structure:
        return _hit(
            "high_entropy",
            config.points["high_entropy"],
            {"entropy": round(entropy, 2), "name": name},
            f"Host name {name} looks random (entropy {entropy:.2f})",
        )
    return None


#### Rule ip_host: the host is an IP address instead of a domain name.
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.is_ip.
#### Returns a Hit with the address, or None.
def ip_host(target: Target, config: RuleConfig) -> Hit | None:
    ### The host is an IP address.
    if target.is_ip:
        return _hit(
            "ip_host",
            config.points["ip_host"],
            {"host": target.host_ascii},
            f"Host {target.host_ascii} is an IP address",
        )
    return None


#### Rule ip_obfuscated: the IP address is written in an unusual form (e.g. one integer).
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.ip_obfuscated.
#### Returns a Hit with the address, or None.
def ip_obfuscated(target: Target, config: RuleConfig) -> Hit | None:
    ### The IP address was written in an obfuscated form.
    if target.ip_obfuscated:
        return _hit(
            "ip_obfuscated",
            config.points["ip_obfuscated"],
            {"host": target.host_ascii},
            f"IP address {target.host_ascii} is written in an unusual form",
        )
    return None


#### Rule shortener: the registrable domain is a link shortener.
#### Needs target: decomposed address; config: rule configuration.
#### Looks the registrable domain up in the shared shortener list.
#### Returns a Hit with the domain, or None.
def shortener(target: Target, config: RuleConfig) -> Hit | None:
    ### The domain is a known link shortener.
    if is_shortener(target, config):
        return _hit(
            "shortener",
            config.points["shortener"],
            {"domain": target.registrable_domain},
            f"Link uses the shortener {target.registrable_domain}",
        )
    return None


#### Rule platform: the page is on a platform where anyone can create a site.
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.on_platform; this is the only signal of free hosting sent to the judge.
#### Returns a Hit with the registrable domain, or None.
def platform(target: Target, config: RuleConfig) -> Hit | None:
    ### The page is on a shared platform.
    if target.on_platform:
        return _hit(
            "platform",
            config.points["platform"],
            {"domain": target.registrable_domain},
            f"Page is hosted on a shared platform ({target.registrable_domain})",
        )
    return None


#### Rule platform_support_path: a page on a platform has a support-themed path segment.
#### Needs target: decomposed address; config: rule configuration.
#### Requires on_platform and looks for the first lowercase path segment on the support list.
#### Returns a Hit with that segment, or None.
def platform_support_path(target: Target, config: RuleConfig) -> Hit | None:
    ### The page is not on a platform: the rule does not apply.
    if not target.on_platform:
        return None
    ## First support-themed segment of the path, or None.
    segment = next((s for s in path_segments(target) if s.lower() in config.support_segments), None)
    ### A support-themed segment was found.
    if segment is not None:
        return _hit(
            "platform_support_path",
            config.points["platform_support_path"],
            {"segment": segment.lower()},
            f"Page on a shared platform has a '{segment.lower()}' path",
        )
    return None


#### Rule long_numeric_token: a path segment is a long run of digits.
#### Needs target: decomposed address; config: rule configuration.
#### Looks for the first segment made only of ASCII digits with at least min_numeric_digits
#### of them.
#### Returns a Hit with the segment length, or None.
def long_numeric_token(target: Target, config: RuleConfig) -> Hit | None:
    ## First all-digit segment that is long enough, or None.
    token = next(
        (
            s
            for s in path_segments(target)
            # isascii excludes other Unicode digits such as "²", which isdigit accepts.
            if s.isascii() and s.isdigit() and len(s) >= config.min_numeric_digits
        ),
        None,
    )
    ### A long numeric segment was found.
    if token is not None:
        return _hit(
            "long_numeric_token",
            config.points["long_numeric_token"],
            {"digits": len(token)},
            f"Path contains a {len(token)}-digit number",
        )
    return None


#### Rule idn: the host has internationalized labels (punycode).
#### Needs target: decomposed address; config: rule configuration.
#### Reads target.is_idn.
#### Returns a Hit with both forms of the host, or None.
def idn(target: Target, config: RuleConfig) -> Hit | None:
    ### The host contains internationalized labels.
    if target.is_idn:
        return _hit(
            "idn",
            config.points["idn"],
            {"host_ascii": target.host_ascii, "host_unicode": target.host_unicode},
            f"Host {target.host_unicode} uses international characters",
        )
    return None


## Every lexical rule, in the order of the rule table.
RULES: tuple[Rule, ...] = (
    suspicious_tld,
    nonstandard_port,
    long_url,
    many_subdomains,
    userinfo,
    backslash,
    multiple_slashes,
    hyphen,
    keyword,
    high_entropy,
    ip_host,
    ip_obfuscated,
    shortener,
    platform,
    platform_support_path,
    long_numeric_token,
    idn,
)
