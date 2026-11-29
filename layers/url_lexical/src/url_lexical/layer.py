from pathlib import Path

from strata_def_contracts import MAX_REASONS, LayerInput, LayerResult, Target, load_manifest
from strata_def_core.layer_runtime import LayerOutcome, run_layer
from strata_def_core.resources import (
    SHORTENERS_FILE,
    file_fingerprint,
    load_shorteners,
    platforms_fingerprint,
    resources_dir,
)

from url_lexical.rules import (
    RULES,
    Hit,
    RuleConfig,
    found_keywords,
    has_nonstandard_port,
    is_shortener,
    load_config,
    name_entropy,
    subdomain_count,
    tld,
)

## Manifest of this layer, read from layer.yaml in the layer's root folder
## (layers/url_lexical/layer.yaml, two folders above src/url_lexical/).
MANIFEST = load_manifest(Path(__file__).resolve().parents[2] / "layer.yaml")

## Location of the file with the points, thresholds and lists of the rules.
RULES_PATH = Path(__file__).resolve().parent / "rules.yaml"

## Rule configuration with the shared shortener list from the resources folder.
CONFIG = load_config(RULES_PATH, load_shorteners())

## Highest score the layer can give.
MAX_SCORE = 100.0

## Versions of the data files this layer reads, for replay and audit.
ARTIFACT_VERSIONS = {
    "rules": file_fingerprint(RULES_PATH),
    "shorteners": file_fingerprint(resources_dir() / SHORTENERS_FILE),
    "platforms": platforms_fingerprint(),
}


#### Assesses the scan target with the lexical rules.
#### Needs layer_input: input of the scan; only the decomposed target is read.
#### Runs every rule, sums the points of those that fired and caps the sum at MAX_SCORE;
#### keeps the reasons of the highest-scoring rules up to the contract limit and adds the
#### flat features. No rule firing gives the score 0.0, which is an assessment, not a
#### missing result.
#### Returns the LayerOutcome; run_layer turns it into the LayerResult.
async def assess(layer_input: LayerInput) -> LayerOutcome:
    ## Decomposed address of the scan.
    target = layer_input.target
    ## Rules that fired, in rule order.
    hits = _fire_rules(target, CONFIG)
    return LayerOutcome(
        score=min(MAX_SCORE, float(sum(hit.points for hit in hits))),
        reasons=[hit.reason for hit in _top_hits(hits)],
        features=_features(target, CONFIG),
        artifact_versions=ARTIFACT_VERSIONS,
    )


#### Runs every lexical rule on the target.
#### Needs target: decomposed address; config: rule configuration.
#### Calls each rule of RULES in order and keeps the ones that fired.
#### Returns the list of Hits, empty when no rule fired.
def _fire_rules(target: Target, config: RuleConfig) -> list[Hit]:
    return [hit for rule in RULES if (hit := rule(target, config)) is not None]


#### Picks the hits whose reasons go into the result.
#### Needs hits: rules that fired, in rule order.
#### Sorts by points from highest to lowest (stable, so ties keep rule order) and keeps at
#### most MAX_REASONS; the score still counts every hit.
#### Returns the chosen hits.
def _top_hits(hits: list[Hit]) -> list[Hit]:
    return sorted(hits, key=lambda hit: hit.points, reverse=True)[:MAX_REASONS]


#### Builds the flat feature summary of the target.
#### Needs target: decomposed address; config: rule configuration.
#### Reads the same values the rules use; names and texts do not exist for an IP host, so
#### tld is "" and the name-based numbers are 0 there. domain_entropy skips punycode labels,
#### like the high_entropy rule.
#### Returns a dict of feature names to numbers, flags or short texts.
def _features(target: Target, config: RuleConfig) -> dict[str, bool | int | float | str]:
    return {
        "url_length": len(target.url),
        "subdomain_count": subdomain_count(target),
        "domain_entropy": round(name_entropy(target), 2),
        "keyword_count": len(found_keywords(target, config)),
        "is_ip": target.is_ip,
        "ip_obfuscated": target.ip_obfuscated,
        "is_idn": target.is_idn,
        "has_userinfo": target.has_userinfo,
        "has_backslash": target.has_backslash,
        "on_platform": target.on_platform,
        "is_shortener": is_shortener(target, config),
        "nonstandard_port": has_nonstandard_port(target, config),
        "tld": tld(target),
    }


#### Runs this layer for one scan; the only entry point of the layer.
#### Needs layer_input: input of the scan.
#### Passes the manifest and assess to run_layer, which applies the shared rules (disabled
#### layer, passed deadline, exceptions, role check).
#### Returns the LayerResult, or None when the layer is disabled for this scan.
async def run(layer_input: LayerInput) -> LayerResult | None:
    return await run_layer(MANIFEST, assess, layer_input)
