from typing import Annotated, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)

from strata_def_contracts.common import (
    CONTRACT_VERSION,
    MAX_FEATURE_TEXT,
    MAX_FEATURES,
    MAX_REASONS,
    ContractModel,
    ContractVersion,
    Effect,
    ErrorText,
    LayerId,
    ReasonCode,
    ResultSource,
    SemVer,
    SkipReason,
    Status,
    Text,
    check_integer_range,
)

## Value of a feature: a number, a flag or a short text, never a list or a dict.
FeatureValue = Annotated[
    bool | int | float | Annotated[Text, StringConstraints(max_length=MAX_FEATURE_TEXT)],
    BeforeValidator(check_integer_range),
]

## Value of a reason parameter: a number, a flag or a text.
ParamValue = Annotated[bool | int | float | Text, BeforeValidator(check_integer_range)]

## Skip reasons written by the aggregator on behalf of a layer that did not run.
_AGGREGATOR_SKIP_REASONS = frozenset({SkipReason.DISABLED, SkipReason.DEPENDENCY_FAILED})

## Skip reasons written by the layer itself.
_LAYER_SKIP_REASONS = frozenset({SkipReason.DEADLINE_PASSED, SkipReason.NOT_APPLICABLE})


##### One explanation of a layer's score: a code with concrete values and an English sentence.
class Reason(ContractModel):
    ## Reason code "<layer_id>.<name>", e.g. "url_brand.typosquat".
    code: ReasonCode
    ## Whether the reason raises or lowers the risk.
    effect: Effect
    ## Concrete values behind the reason, e.g. brand, edit distance, domain age.
    params: dict[Text, ParamValue] = Field(default_factory=dict)
    ## English sentence for logs, the admin panel and the JEV judge; the extension builds
    ## its own PL/LT/EN sentence from code and params.
    text: Text


##### Output of one layer for one scan: status, raw score, reasons and a flat feature summary.
class LayerResult(ContractModel):
    ## Contract version of the message, "major.minor".
    contract_version: ContractVersion = CONTRACT_VERSION
    ## Id of the scan this result belongs to, UUID version 7.
    scan_id: UUID7
    ## Id of the layer that the result describes.
    layer_id: LayerId
    ## Version of that layer in SemVer form.
    layer_version: SemVer
    ## Versions of artifacts used, e.g. {"model": "url-model-v1", "brands": "a3f9c1"}.
    artifact_versions: dict[Text, Text] = Field(default_factory=dict)
    ## Who wrote the result: the layer, or the aggregator as a substitute.
    source: ResultSource
    ## Outcome of the layer.
    status: Status
    ## Why the layer was skipped; set exactly when status is "skipped".
    skip_reason: SkipReason | None = None
    ## Raw risk score 0-100; None whenever the score was not computed.
    score: float | None = Field(default=None, ge=0, le=100)
    ## Explanations of the score, at most MAX_REASONS.
    reasons: list[Reason] = Field(default_factory=list, max_length=MAX_REASONS)
    ## Flat summary of the layer's features, at most MAX_FEATURES entries.
    features: dict[Text, FeatureValue] = Field(default_factory=dict, max_length=MAX_FEATURES)
    ## Full final address found by the Scraper; None for other layers.
    final_url: Text | None = None
    ## Data produced by a collector layer, e.g. {"snapshot_id": "..."}.
    produced: dict[Text, Text] | None = None
    ## Reference to raw data gathered by the layer, for replay and audit.
    evidence: Text | None = None
    ## Error details for logs and the admin panel; set only when status is "error".
    error: ErrorText | None = None
    ## Whether the result arrived after the verdict was given.
    late: bool = False
    ## Whether the result was computed without part of the data.
    partial: bool = False
    ## Moment the layer started, with time zone.
    started_at: AwareDatetime
    ## Moment the layer finished, with time zone; not earlier than started_at.
    finished_at: AwareDatetime
    ## Time the layer worked, in milliseconds.
    latency_ms: int = Field(ge=0)

    #### Checks the cross-field rules of the layer result.
    #### Needs the validated fields of the model.
    #### Runs each rule check in turn; the first broken rule raises ValueError.
    #### Returns the model itself.
    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        self._check_score_matches_status()
        self._check_skip_reason_matches_status()
        self._check_source_matches_outcome()
        self._check_error_matches_status()
        self._check_reason_code_prefix()
        self._check_finished_after_started()
        return self

    #### Checks that a score is present only for a successful result.
    #### Needs status and score.
    #### Rejects a score when status is not "ok". The reverse ("ok" implies a score) is not
    #### enforced: a collector layer such as the Scraper returns "ok" with score None, and
    #### the contract does not know the layer's role. The aggregator, which reads the
    #### manifest, tells assessors from collectors.
    #### Returns nothing.
    def _check_score_matches_status(self) -> None:
        ### A score came with a status other than "ok": reject.
        if self.status != Status.OK and self.score is not None:
            raise ValueError("score must be None unless status is 'ok'")

    #### Checks that a skip reason is given exactly for a skipped result.
    #### Needs status and skip_reason.
    #### Compares "status is skipped" with "skip_reason is set".
    #### Returns nothing.
    def _check_skip_reason_matches_status(self) -> None:
        ### A skipped result without a reason, or a reason without the skipped status: reject.
        if (self.status == Status.SKIPPED) != (self.skip_reason is not None):
            raise ValueError("skip_reason must be set exactly when status is 'skipped'")

    #### Checks that substitute outcomes come from the aggregator and the layer's own skips
    #### from the layer.
    #### Needs status, skip_reason and source.
    #### Requires source "aggregator" for a timeout and for skips "disabled" and
    #### "dependency_failed"; requires source "layer" for skips "deadline_passed" and
    #### "not_applicable".
    #### Returns nothing.
    def _check_source_matches_outcome(self) -> None:
        ### A timeout not written by the aggregator: reject.
        if self.status == Status.TIMEOUT and self.source != ResultSource.AGGREGATOR:
            raise ValueError("a 'timeout' result must have source 'aggregator'")
        ### A skip the aggregator decides on, written by someone else: reject.
        if self.skip_reason in _AGGREGATOR_SKIP_REASONS and self.source != ResultSource.AGGREGATOR:
            raise ValueError(f"skip_reason {self.skip_reason!r} requires source 'aggregator'")
        ### A skip the layer decides on, written by someone else: reject.
        if self.skip_reason in _LAYER_SKIP_REASONS and self.source != ResultSource.LAYER:
            raise ValueError(f"skip_reason {self.skip_reason!r} requires source 'layer'")

    #### Checks that error details come only with an error status.
    #### Needs status and error.
    #### Rejects error text when status is not "error".
    #### Returns nothing.
    def _check_error_matches_status(self) -> None:
        ### Error details with a status other than "error": reject.
        if self.error is not None and self.status != Status.ERROR:
            raise ValueError("error must be None unless status is 'error'")

    #### Checks that every reason belongs to the layer that produced the result.
    #### Needs layer_id and reasons.
    #### Compares the prefix of each reason code with "<layer_id>.".
    #### Returns nothing.
    def _check_reason_code_prefix(self) -> None:
        ## Prefix every reason code of this layer must start with.
        prefix = f"{self.layer_id}."
        ### Go through the reasons one by one.
        for reason in self.reasons:
            ### The reason belongs to a different layer: reject.
            if not reason.code.startswith(prefix):
                raise ValueError(f"reason code {reason.code!r} must start with {prefix!r}")

    #### Checks that the layer did not finish before it started.
    #### Needs started_at and finished_at.
    #### Compares the two moments.
    #### Returns nothing.
    def _check_finished_after_started(self) -> None:
        ### The finish time is earlier than the start time: reject.
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")
