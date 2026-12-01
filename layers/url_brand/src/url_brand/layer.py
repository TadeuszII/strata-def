from pathlib import Path

from strata_def_contracts import MAX_REASONS, Effect, LayerInput, LayerResult, Reason, load_manifest
from strata_def_core.layer_runtime import LayerOutcome, run_layer
from strata_def_core.resources import (
    brands_fingerprint,
    confusables_fingerprint,
    file_fingerprint,
    platforms_fingerprint,
)

from url_brand.matching import BrandMatch, Evidence, match_score, match_target
from url_brand.permutations import DNSTWIST_VERSION, build_permutation_table
from url_brand.references import load_references
from url_brand.rules import load_config

## Manifest of this layer, read from layer.yaml in the layer's root folder
## (layers/url_brand/layer.yaml, two folders above src/url_brand/).
MANIFEST = load_manifest(Path(__file__).resolve().parents[2] / "layer.yaml")

## Location of the file with the points and thresholds of the rules.
RULES_PATH = Path(__file__).resolve().parent / "rules.yaml"

## Rule configuration read from rules.yaml.
CONFIG = load_config(RULES_PATH)

## Prefix of every reason code of this layer.
CODE_PREFIX = "url_brand."

## Versions of the data this layer reads, for replay and audit. The platform list is used
## through on_platform and the decomposition of the official domains by parse_target.
ARTIFACT_VERSIONS = {
    "brands": brands_fingerprint(),
    "confusables": confusables_fingerprint(),
    "platforms": platforms_fingerprint(),
    "dnstwist": DNSTWIST_VERSION,
    "rules": file_fingerprint(RULES_PATH),
}


#### Assesses whether the address uses a protected brand.
#### Needs layer_input: input of the scan; only the decomposed target is read. Uses the
#### reference names and the permutation table, both built on the first call and cached.
#### Matches the target with the brands; the score is the highest points of the evidence,
#### the reasons are the strongest evidence up to the contract limit, and the flat features
#### summarize the match. No evidence gives the score 0.0, which is an assessment, not a
#### missing result.
#### Returns the LayerOutcome; run_layer turns it into the LayerResult.
async def assess(layer_input: LayerInput) -> LayerOutcome:
    ## Outcome of matching the target with the brands.
    match = match_target(
        layer_input.target,
        CONFIG,
        load_references(CONFIG.min_name_length),
        build_permutation_table(),
    )
    return LayerOutcome(
        score=match_score(match),
        reasons=[_reason(evidence) for evidence in match.evidence[:MAX_REASONS]],
        features=_features(match),
        artifact_versions=ARTIFACT_VERSIONS,
    )


#### Turns one piece of evidence into a reason.
#### Needs evidence: kept evidence of the match.
#### Puts the full values into params (the matched text stays whole, also from the
#### userinfo) and adds the distance and similarity of an approximate comparison; the text
#### comes from _text.
#### Returns the Reason, raising the risk.
def _reason(evidence: Evidence) -> Reason:
    ## Concrete values behind the reason.
    params: dict[str, bool | int | float | str] = {
        "brand": evidence.brand,
        "official": evidence.official,
        "matched": evidence.matched,
        "part": evidence.part,
        "method": evidence.method,
        "points": evidence.points,
    }
    ### The evidence comes from an approximate comparison: add its measures.
    if evidence.distance >= 0:
        params["distance"] = evidence.distance
        params["similarity"] = evidence.similarity
    return Reason(
        code=CODE_PREFIX + evidence.code,
        effect=Effect.RAISES,
        params=params,
        text=_text(evidence),
    )


#### Writes the English sentence of a reason.
#### Needs evidence: kept evidence of the match.
#### The text goes to the external JEV judge, which receives only url_redacted, so it names
#### only the brand and its official domain from the brand list and the part of the address;
#### the matched text, which may come from the userinfo, stays in params only.
#### Returns the neutral sentence.
def _text(evidence: Evidence) -> str:
    ## Display name of the brand.
    brand = evidence.brand
    ### Pick the sentence by the rule of the evidence.
    match evidence.rule:
        ### Look-alike characters in the domain name.
        case "homoglyph":
            return f"Domain name imitates the brand name of {brand} with look-alike characters"
        ### Domain from the dnstwist permutation table.
        case "typosquat_permutation":
            return (
                f"Domain is a {evidence.method} variant of the {brand} domain {evidence.official}"
            )
        ### Domain name spelled almost like the brand name.
        case "typosquat_similarity":
            return (
                f"Domain name is spelled almost like the brand name of {brand} "
                f"(similarity {evidence.similarity:.2f})"
            )
        ### Brand name in the domain name.
        case "in_domain":
            return f"Domain name contains the brand name of {brand} outside its official domains"
        ### Brand name or official domain in the subdomain.
        case "in_subdomain":
            return f"Subdomain contains the brand name of {brand} ({evidence.official})"
        ### Brand name before "@".
        case "in_userinfo":
            return f"Brand name of {brand} appears before @ in the address"
        ### Brand name in the path, the only rule left.
        case _:
            return f"Path of the address contains the brand name of {brand}"


#### Builds the flat feature summary of a match.
#### Needs match: outcome of match_target.
#### Reads the kept evidence and the similarity measure; a missing value is "" for text,
#### -1 for a number and False for a flag, never None.
#### Returns a dict of feature names to numbers, flags or short texts.
def _features(match: BrandMatch) -> dict[str, bool | int | float | str]:
    ## Rules of the kept evidence.
    rules = {evidence.rule for evidence in match.evidence}
    return {
        "official_domain": match.official_domain,
        "matched_brand": match.evidence[0].brand if match.evidence else "",
        "best_similarity": match.best_similarity,
        "damerau_distance": match.damerau_distance,
        "homoglyph_match": "homoglyph" in rules,
        "permutation_match": "typosquat_permutation" in rules,
        "brand_in_subdomain": "in_subdomain" in rules,
        "brand_in_userinfo": "in_userinfo" in rules,
        "brand_in_path": "in_path" in rules,
        "short_brand_match": any(evidence.short for evidence in match.evidence),
    }


#### Runs this layer for one scan; the only entry point of the layer.
#### Needs layer_input: input of the scan.
#### Passes the manifest and assess to run_layer, which applies the shared rules (disabled
#### layer, passed deadline, exceptions, role check).
#### Returns the LayerResult, or None when the layer is disabled for this scan.
async def run(layer_input: LayerInput) -> LayerResult | None:
    return await run_layer(MANIFEST, assess, layer_input)
