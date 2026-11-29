from typing import Self

from pydantic import UUID7, AwareDatetime, Field, model_validator

from strata_def_contracts.common import (
    CONTRACT_VERSION,
    ContractModel,
    ContractVersion,
    JudgeInputMode,
    LayerId,
    SemVer,
    SkipReason,
    Status,
    VerdictSource,
    VerdictValue,
)
from strata_def_contracts.layer_result import Reason


##### Judge that produced the verdict: its id, version and the input mode it received.
class JudgeInfo(ContractModel):
    ## Judge id, e.g. "meta_model".
    id: str
    ## Judge version in SemVer form.
    version: SemVer
    ## Input mode in which layer results were given to the judge.
    input_mode: JudgeInputMode


##### Short view of one layer in the verdict: state, skip reason, raw and calibrated score,
##### reasons.
class LayerSummary(ContractModel):
    ## Id of the summarized layer.
    layer_id: LayerId
    ## Outcome of the layer.
    state: Status
    ## Why the layer was skipped; set exactly when state is "skipped".
    skip_reason: SkipReason | None = None
    ## Raw score 0-100; set only when state is "ok".
    score: float | None = Field(default=None, ge=0, le=100)
    ## Calibrated score 0-100; set only when state is "ok".
    score_calibrated: float | None = Field(default=None, ge=0, le=100)
    ## Reasons reported by the layer.
    reasons: list[Reason] = Field(default_factory=list)

    #### Checks the cross-field rules of the layer summary.
    #### Needs the validated fields of the model.
    #### Runs each rule check in turn; the first broken rule raises ValueError.
    #### Returns the model itself.
    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        self._check_scores_match_state()
        self._check_skip_reason_matches_state()
        return self

    #### Checks that scores are present only for a successful layer.
    #### Needs state, score and score_calibrated.
    #### Rejects either score when state is not "ok".
    #### Returns nothing.
    def _check_scores_match_state(self) -> None:
        ## Whether any of the two scores is filled in.
        has_score = self.score is not None or self.score_calibrated is not None
        ### A score came with a state other than "ok": reject.
        if has_score and self.state != Status.OK:
            raise ValueError("score and score_calibrated must be None unless state is 'ok'")

    #### Checks that a skip reason is given exactly for a skipped layer.
    #### Needs state and skip_reason.
    #### Compares "state is skipped" with "skip_reason is set".
    #### Returns nothing.
    def _check_skip_reason_matches_state(self) -> None:
        ### A skipped layer without a reason, or a reason without the skipped state: reject.
        if (self.state == Status.SKIPPED) != (self.skip_reason is not None):
            raise ValueError("skip_reason must be set exactly when state is 'skipped'")


##### Where the link really leads; the extension builds its own rules from these fields.
class Navigation(ContractModel):
    ## Final address without userinfo, query and fragment.
    final_url_redacted: str
    ## Registrable domain of the final address.
    final_registrable_domain: str
    ## Whether the final address is on a platform where anyone can create a page.
    final_on_platform: bool
    ## Whether the final address is a link shortener.
    final_is_shortener: bool
    ## Addresses of the redirect chain without parameters, in order.
    chain_redacted: list[str]


##### Summary of the sub-scan of the final address, so the user sees where the link leads.
class Subscan(ContractModel):
    ## Id of the sub-scan, UUID version 7.
    scan_id: UUID7
    ## Final address scanned by the sub-scan, redacted.
    url_redacted: str
    ## Layers of the sub-scan with their reasons.
    layers: list[LayerSummary]


##### Final decision for one scan (one verdict per scan): value, risk, judge, layer
##### summaries and the layers that gave no score.
class Verdict(ContractModel):
    ## Contract version of the message, "major.minor".
    contract_version: ContractVersion = CONTRACT_VERSION
    ## Id of the scan the verdict decides, UUID version 7.
    scan_id: UUID7
    ## What the verdict is based on.
    source: VerdictSource
    ## Decision returned to the user.
    verdict: VerdictValue
    ## Risk 0-100; required for sources "layers" and "cache", None for "allowlist".
    risk: float | None = Field(default=None, ge=0, le=100)
    ## Judge that decided; required for source "layers", None for "allowlist".
    judge: JudgeInfo | None = None
    ## Summaries of the layers of this scan; empty for source "allowlist".
    layers: list[LayerSummary] = Field(default_factory=list)
    ## Summary of the sub-scan of the final address, or None.
    subscan: Subscan | None = None
    ## Final address and redirect chain, or None.
    navigation: Navigation | None = None
    ## Ids of the enabled layers in `layers` whose state is not "ok", in the same order;
    ## layers skipped as "disabled" are not listed.
    missing_layers: list[LayerId] = Field(default_factory=list)
    ## Moment the verdict was given, with time zone.
    decided_at: AwareDatetime

    #### Checks the cross-field rules of the verdict.
    #### Needs the validated fields of the model.
    #### Runs each rule check in turn; the first broken rule raises ValueError.
    #### Returns the model itself.
    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        self._check_fields_match_source()
        self._check_missing_layers()
        return self

    #### Checks which fields each verdict source must or must not fill in.
    #### Needs source, risk, judge and layers.
    #### "layers" requires judge and risk; "cache" requires risk copied from the original
    #### verdict; "allowlist" requires judge and risk to be None and layers to be empty.
    #### Returns nothing.
    def _check_fields_match_source(self) -> None:
        ### Branch on what the verdict is based on: layers, cache or allowlist.
        match self.source:
            ### Verdict from fresh layer results: the judge and the risk must be known.
            case VerdictSource.LAYERS:
                ### The judge or the risk is missing: reject.
                if self.judge is None or self.risk is None:
                    raise ValueError("source 'layers' requires judge and risk")
            ### Verdict copied from the cache: the original risk must be carried over.
            case VerdictSource.CACHE:
                ### The risk is missing: reject.
                if self.risk is None:
                    raise ValueError("source 'cache' requires risk")
            ### Verdict from the allowlist: no layers ran and no judge decided.
            case VerdictSource.ALLOWLIST:
                ### A judge, a risk or layer summaries are present: reject.
                if self.judge is not None or self.risk is not None or self.layers:
                    raise ValueError(
                        "source 'allowlist' requires judge and risk None and no layers"
                    )

    #### Checks that missing_layers lists exactly the enabled layers without an "ok" state.
    #### Needs layers and missing_layers.
    #### Collects, in layer order, the ids of layers whose state is not "ok", leaving out
    #### layers disabled for this scan (state "skipped" with skip_reason "disabled"), and
    #### compares them with missing_layers. A disabled layer is not a gap in the scan;
    #### timeout, error and the other skip reasons are.
    #### Returns nothing.
    def _check_missing_layers(self) -> None:
        ## Ids of the enabled layers that gave no score, in the order of `layers`.
        expected = [
            layer.layer_id
            for layer in self.layers
            if layer.state != Status.OK
            and not (layer.state == Status.SKIPPED and layer.skip_reason == SkipReason.DISABLED)
        ]
        ### The declared list differs from the computed one: reject.
        if self.missing_layers != expected:
            raise ValueError(
                f"missing_layers must be {expected} (enabled layers whose state is not 'ok'), "
                f"got {self.missing_layers}"
            )
