import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from strata_def_contracts import (
    JudgeInputMode,
    Mode,
    Origin,
    ResultSource,
    SkipReason,
    Status,
    VerdictSource,
    VerdictValue,
)

from strata_def_core.db.base import JSON_TYPE, Base, allowed_values
from strata_def_core.ids import new_uuid7


##### One scan of one address: where it came from, the address in parts and its current status.
##### The id is always given by the API, so it has no default.
class Scan(Base):
    ## Table name.
    __tablename__ = "scans"
    ## Rules between columns, allowed values and indexes.
    __table_args__ = (
        CheckConstraint("depth IN (0, 1)", name="depth_allowed"),
        CheckConstraint("(depth = 1) = (parent_scan_id IS NOT NULL)", name="depth_matches_parent"),
        CheckConstraint(
            "(mode = 'replay') = (replay_of_scan_id IS NOT NULL)", name="mode_matches_replay"
        ),
        CheckConstraint(
            "(status = 'cached') = (cached_from_scan_id IS NOT NULL)", name="status_matches_cache"
        ),
        CheckConstraint("(status = 'queued') = (final_at IS NULL)", name="status_matches_final_at"),
        allowed_values("origin", Origin),
        allowed_values("mode", Mode),
        allowed_values("scheme", ("http", "https")),
        allowed_values("status", ("queued", "final", "cached", "failed")),
        Index(None, "created_at"),
        Index(None, "registrable_domain"),
    )

    ## Id of the scan, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    ## Parent scan of a sub-scan of the final address; None for a top scan.
    parent_scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scans.id"))
    ## Nesting level: 0 for a top scan, 1 for a sub-scan.
    depth: Mapped[int] = mapped_column(SmallInteger)
    ## Scan repeated by this one; set only in replay mode.
    replay_of_scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scans.id"))
    ## Experiment the scan belongs to; None outside experiments.
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("experiments.id"))
    ## Known label of the scanned address; None when it is not known.
    ground_truth_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ground_truth.id"))
    ## Page snapshot the scan used; None without one.
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("snapshots.id"))
    ## Earlier scan whose verdict was reused; set only with status "cached".
    cached_from_scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scans.id"))
    ## Where the request came from, a value of Origin.
    origin: Mapped[str]
    ## How the scan runs, a value of Mode.
    mode: Mapped[str]
    ## Full address as requested.
    url_full: Mapped[str]
    ## Address without userinfo, query and fragment.
    url_redacted: Mapped[str]
    ## URL scheme, "http" or "https".
    scheme: Mapped[str]
    ## Host in ASCII (punycode) form.
    host_ascii: Mapped[str]
    ## Host in Unicode form.
    host_unicode: Mapped[str]
    ## Registrable domain of the host; "" for IP addresses.
    registrable_domain: Mapped[str]
    ## Public suffix of the host; "" for IP addresses.
    suffix: Mapped[str]
    ## Current status: "queued", "final", "cached" or "failed".
    status: Mapped[str]
    ## Contract version the scan was made with, "major.minor".
    contract_version: Mapped[str]
    ## Moment the scan was created.
    created_at: Mapped[datetime]
    ## Moment the scan ended; None while it is queued.
    final_at: Mapped[datetime | None]


##### Result of one layer for one scan, with at most one row per layer in a scan.
class LayerResultRow(Base):
    ## Table name.
    __tablename__ = "layer_results"
    ## Rules between columns, allowed values and indexes.
    __table_args__ = (
        UniqueConstraint("scan_id", "layer_id"),
        CheckConstraint("score >= 0 AND score <= 100", name="score_range"),
        CheckConstraint("score IS NULL OR status = 'ok'", name="score_only_when_ok"),
        CheckConstraint(
            "(status = 'skipped') = (skip_reason IS NOT NULL)", name="skip_reason_matches_status"
        ),
        CheckConstraint("error IS NULL OR status = 'error'", name="error_only_when_error"),
        CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        CheckConstraint("latency_ms >= 0", name="latency_ms_not_negative"),
        allowed_values("source", ResultSource),
        allowed_values("status", Status),
        allowed_values("skip_reason", SkipReason),
        Index(None, "layer_id", "status"),
    )

    ## Id of the row, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Scan the result belongs to; the result is deleted with it.
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"))
    ## Contract version of the result, "major.minor".
    contract_version: Mapped[str]
    ## Id of the layer, e.g. "url_brand".
    layer_id: Mapped[str]
    ## Version of the layer in SemVer form.
    layer_version: Mapped[str]
    ## Versions of the artifacts the layer used, by artifact name.
    artifact_versions: Mapped[dict[str, Any]]
    ## Who wrote the result, a value of ResultSource.
    source: Mapped[str]
    ## Outcome of the layer, a value of Status.
    status: Mapped[str]
    ## Why the layer was skipped, a value of SkipReason; set exactly with status "skipped".
    skip_reason: Mapped[str | None]
    ## Raw risk score 0-100; None when it was not computed.
    score: Mapped[float | None]
    ## Explanations of the score.
    reasons: Mapped[list[Any]]
    ## Flat summary of the features of the layer, by feature name.
    features: Mapped[dict[str, Any]]
    ## Full final address found by the layer; None when it found none.
    final_url_full: Mapped[str | None]
    ## Final address without userinfo, query and fragment; None when there is none.
    final_url_redacted: Mapped[str | None]
    ## Data produced by a collector layer; None for other layers.
    produced: Mapped[dict[str, Any] | None]
    ## Object storage key of the raw data gathered by the layer; None when not stored.
    evidence_key: Mapped[str | None]
    ## Error details as JSON; set only with status "error".
    error: Mapped[Any | None] = mapped_column(JSON_TYPE, nullable=True)
    ## Whether the result arrived after the verdict.
    late: Mapped[bool]
    ## Whether the result was computed without part of the data.
    partial: Mapped[bool]
    ## Moment the layer started.
    started_at: Mapped[datetime]
    ## Moment the layer finished; not earlier than started_at.
    finished_at: Mapped[datetime]
    ## Time the layer worked, in milliseconds.
    latency_ms: Mapped[int]


##### Verdict of one judge for one scan. The decisive verdict is the answer given to the user;
##### the other rows are judges working in shadow mode.
class VerdictRow(Base):
    ## Table name.
    __tablename__ = "verdicts"
    ## Rules between columns, allowed values and indexes.
    __table_args__ = (
        UniqueConstraint("scan_id", "judge_id", "input_mode", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "source <> 'layers' OR (judge_id IS NOT NULL AND judge_version IS NOT NULL "
            "AND input_mode IS NOT NULL AND risk IS NOT NULL)",
            name="layers_source_complete",
        ),
        CheckConstraint(
            "num_nulls(judge_id, judge_version, input_mode) IN (0, 3)",
            name="judge_complete_or_empty",
        ),
        CheckConstraint("source <> 'cache' OR risk IS NOT NULL", name="cache_source_has_risk"),
        CheckConstraint(
            "source <> 'allowlist' OR (judge_id IS NULL AND risk IS NULL)",
            name="allowlist_source_without_judge",
        ),
        CheckConstraint("risk >= 0 AND risk <= 100", name="risk_range"),
        CheckConstraint("tokens >= 0", name="tokens_not_negative"),
        CheckConstraint("latency_ms >= 0", name="latency_ms_not_negative"),
        allowed_values("source", VerdictSource),
        allowed_values("input_mode", JudgeInputMode),
        allowed_values("verdict", VerdictValue),
        Index(
            "uq_verdicts_decisive_scan_id",
            "scan_id",
            unique=True,
            postgresql_where=text("is_decisive"),
        ),
        Index(None, "scan_id", "is_decisive"),
    )

    ## Id of the row, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Scan the verdict decides; the verdict is deleted with it.
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"))
    ## Contract version of the verdict, "major.minor".
    contract_version: Mapped[str]
    ## What the verdict is based on, a value of VerdictSource.
    source: Mapped[str]
    ## Id of the judge; None for a verdict from the allowlist.
    judge_id: Mapped[str | None]
    ## Version of the judge in SemVer form; None without a judge.
    judge_version: Mapped[str | None]
    ## Input mode of the judge, a value of JudgeInputMode; None without a judge.
    input_mode: Mapped[str | None]
    ## Whether this verdict is the answer given to the user.
    is_decisive: Mapped[bool]
    ## Decision, a value of VerdictValue.
    verdict: Mapped[str]
    ## Risk 0-100; None for a verdict from the allowlist.
    risk: Mapped[float | None]
    ## Layer scores behind the verdict, as JSON.
    layer_scores: Mapped[Any] = mapped_column(JSON_TYPE, nullable=False)
    ## Ids of the enabled layers that gave no usable result.
    missing_layers: Mapped[list[Any]]
    ## Final address and redirect chain; None when not known.
    navigation: Mapped[dict[str, Any] | None]
    ## Text given to the judge; None for a judge without a text input.
    judge_input: Mapped[str | None]
    ## Unprocessed answer of the judge as JSON; None when there is none.
    judge_raw_output: Mapped[Any | None] = mapped_column(JSON_TYPE, nullable=True)
    ## Number of language model tokens used; None for a judge without a language model.
    tokens: Mapped[int | None]
    ## Time the judge worked, in milliseconds; None when not measured.
    latency_ms: Mapped[int | None]
    ## Moment the verdict was given.
    decided_at: Mapped[datetime]


##### Stored copy of a page: addresses, object storage keys of its files and how it was fetched.
class Snapshot(Base):
    ## Table name.
    __tablename__ = "snapshots"
    ## Rules between columns and allowed values.
    __table_args__ = (
        CheckConstraint(
            "(source = 'import') = (import_dataset IS NOT NULL)",
            name="import_dataset_matches_source",
        ),
        allowed_values("source", ("scraper", "import")),
        allowed_values("egress", ("home", "vpn")),
    )

    ## Id of the snapshot, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    # scans and snapshots point to each other, so this key is added once both tables exist.
    ## Scan that made the snapshot; None for an import or after that scan was deleted.
    created_by_scan_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scans.id", ondelete="SET NULL", use_alter=True)
    )
    ## Where the snapshot came from: "scraper" or "import".
    source: Mapped[str]
    ## Name of the imported data set; set exactly with source "import".
    import_dataset: Mapped[str | None]
    ## Full address where loading the page ended.
    final_url_full: Mapped[str]
    ## Final address without userinfo, query and fragment.
    final_url_redacted: Mapped[str]
    ## HTTP status of the final response; None when not known.
    http_status: Mapped[int | None]
    ## Object storage key of the HTML as received; None when not stored.
    raw_html_key: Mapped[str | None]
    ## Object storage key of the DOM after scripts ran; None when not stored.
    rendered_dom_key: Mapped[str | None]
    ## Object storage key of the screenshot; None when not stored.
    screenshot_key: Mapped[str | None]
    ## Object storage key of the favicon; None when not stored.
    favicon_key: Mapped[str | None]
    ## Object storage key of the network log; None when not stored.
    network_log_key: Mapped[str | None]
    ## Redirect hops from the requested address to the final one, in order.
    navigation_chain: Mapped[list[Any]]
    ## Whether loading stopped before the page finished.
    load_interrupted: Mapped[bool]
    ## Language of the page; None when not known.
    language: Mapped[str | None]
    ## Name and version of the program that loaded the page; None when not known.
    fetcher: Mapped[str | None]
    ## Network the page was fetched through: "home" or "vpn"; None when not known.
    egress: Mapped[str | None]
    ## Moment the page was fetched; None when not known.
    fetched_at: Mapped[datetime | None]
