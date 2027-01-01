# Creates the whole schema: 14 tables with their keys, checks and indexes, without any rows.

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

## Id of this migration.
revision: str = "0001"

## Id of the migration this one follows; None for the first one.
down_revision: str | Sequence[str] | None = None

## Names of the branch this migration starts; None when it starts none.
branch_labels: str | Sequence[str] | None = None

## Ids of other migrations that must run first; None when there are none.
depends_on: str | Sequence[str] | None = None


#### Creates all tables in the order of their foreign keys.
#### Needs the connection opened by env.py and a database without these tables.
#### Creates each table with its checks and then its indexes; the key from snapshots to scans is
#### added as soon as both tables exist.
#### Returns nothing.
def upgrade() -> None:
    # Accounts of the admin panel.
    op.create_table(
        "admins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("login", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admins")),
        sa.UniqueConstraint("login", name=op.f("uq_admins_login")),
    )

    # Versions of the data sets used to train and evaluate the system.
    op.create_table(
        "datasets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column(
            "split_rules",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("content_hash", sa.Text(), nullable=True),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_datasets")),
        sa.UniqueConstraint("name", "version", name=op.f("uq_datasets_name_version")),
    )

    # Known labels of addresses and domains. The address index keeps an MD5, because a B-tree entry
    # holds about 2700 bytes and an address may be longer.
    op.create_table(
        "ground_truth",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("granularity", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("url_redacted", sa.Text(), nullable=True),
        sa.Column("registrable_domain", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("label_source", sa.Text(), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delisted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("conflict", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "granularity <> 'url' OR (url IS NOT NULL AND url_redacted IS NOT NULL)",
            name=op.f("ck_ground_truth_url_granularity_has_url"),
        ),
        sa.CheckConstraint(
            "granularity IN ('url', 'domain')", name=op.f("ck_ground_truth_granularity_allowed")
        ),
        sa.CheckConstraint(
            "label IN ('phishing', 'legit')", name=op.f("ck_ground_truth_label_allowed")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ground_truth")),
    )
    op.create_index(op.f("ix_ground_truth_first_seen"), "ground_truth", ["first_seen"])
    op.create_index(
        "uq_ground_truth_label_source_domain",
        "ground_truth",
        ["label_source", "registrable_domain"],
        unique=True,
        postgresql_where=sa.text("granularity = 'domain'"),
    )
    op.create_index(
        "uq_ground_truth_label_source_url",
        "ground_truth",
        ["label_source", sa.literal_column("md5(url)")],
        unique=True,
        postgresql_where=sa.text("granularity = 'url'"),
    )

    # Stored copies of pages. The key to scans is added below, once that table exists.
    op.create_table(
        "snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_by_scan_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("import_dataset", sa.Text(), nullable=True),
        sa.Column("final_url_full", sa.Text(), nullable=False),
        sa.Column("final_url_redacted", sa.Text(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("raw_html_key", sa.Text(), nullable=True),
        sa.Column("rendered_dom_key", sa.Text(), nullable=True),
        sa.Column("screenshot_key", sa.Text(), nullable=True),
        sa.Column("favicon_key", sa.Text(), nullable=True),
        sa.Column("network_log_key", sa.Text(), nullable=True),
        sa.Column(
            "navigation_chain",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("load_interrupted", sa.Boolean(), nullable=False),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("fetcher", sa.Text(), nullable=True),
        sa.Column("egress", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(source = 'import') = (import_dataset IS NOT NULL)",
            name=op.f("ck_snapshots_import_dataset_matches_source"),
        ),
        sa.CheckConstraint("egress IN ('home', 'vpn')", name=op.f("ck_snapshots_egress_allowed")),
        sa.CheckConstraint(
            "source IN ('scraper', 'import')", name=op.f("ck_snapshots_source_allowed")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshots")),
    )

    # Changes made by admins.
    op.create_table(
        "admin_audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("admin_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["admin_id"], ["admins.id"], name=op.f("fk_admin_audit_log_admin_id_admins")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_audit_log")),
    )

    # Calibration of raw layer scores, with one active map per layer version.
    op.create_table(
        "calibration_maps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("layer_id", sa.Text(), nullable=False),
        sa.Column("layer_version", sa.Text(), nullable=False),
        sa.Column(
            "artifact_versions",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("fitted_on_dataset_id", sa.Uuid(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "method IN ('platt', 'isotonic')", name=op.f("ck_calibration_maps_method_allowed")
        ),
        sa.ForeignKeyConstraint(
            ["fitted_on_dataset_id"],
            ["datasets.id"],
            name=op.f("fk_calibration_maps_fitted_on_dataset_id_datasets"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calibration_maps")),
    )
    op.create_index(
        "uq_calibration_maps_active_layer",
        "calibration_maps",
        ["layer_id", "layer_version"],
        unique=True,
        postgresql_where=sa.text("active"),
    )

    # Labelled entries of each data set with their split.
    op.create_table(
        "dataset_items",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("ground_truth_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("split", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "split IN ('train', 'validation', 'test')", name=op.f("ck_dataset_items_split_allowed")
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_dataset_items_dataset_id_datasets")
        ),
        sa.ForeignKeyConstraint(
            ["ground_truth_id"],
            ["ground_truth.id"],
            name=op.f("fk_dataset_items_ground_truth_id_ground_truth"),
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshots.id"], name=op.f("fk_dataset_items_snapshot_id_snapshots")
        ),
        sa.PrimaryKeyConstraint("dataset_id", "ground_truth_id", name=op.f("pk_dataset_items")),
    )

    # Runs of experiments.
    op.create_table(
        "experiments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=True),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("git_commit", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_experiments_dataset_id_datasets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_experiments")),
    )

    # Settings of each layer.
    op.create_table(
        "layer_settings",
        sa.Column("layer_id", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["admins.id"], name=op.f("fk_layer_settings_updated_by_admins")
        ),
        sa.PrimaryKeyConstraint("layer_id", name=op.f("pk_layer_settings")),
    )

    # Settings of the whole system.
    op.create_table(
        "system_settings",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["admins.id"], name=op.f("fk_system_settings_updated_by_admins")
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_system_settings")),
    )

    # Scans of addresses.
    op.create_table(
        "scans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("parent_scan_id", sa.Uuid(), nullable=True),
        sa.Column("depth", sa.SmallInteger(), nullable=False),
        sa.Column("replay_of_scan_id", sa.Uuid(), nullable=True),
        sa.Column("experiment_id", sa.Uuid(), nullable=True),
        sa.Column("ground_truth_id", sa.Uuid(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("cached_from_scan_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("url_full", sa.Text(), nullable=False),
        sa.Column("url_redacted", sa.Text(), nullable=False),
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("host_ascii", sa.Text(), nullable=False),
        sa.Column("host_unicode", sa.Text(), nullable=False),
        sa.Column("registrable_domain", sa.Text(), nullable=False),
        sa.Column("suffix", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("contract_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("final_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(mode = 'replay') = (replay_of_scan_id IS NOT NULL)",
            name=op.f("ck_scans_mode_matches_replay"),
        ),
        sa.CheckConstraint(
            "(status = 'cached') = (cached_from_scan_id IS NOT NULL)",
            name=op.f("ck_scans_status_matches_cache"),
        ),
        sa.CheckConstraint(
            "(status = 'queued') = (final_at IS NULL)",
            name=op.f("ck_scans_status_matches_final_at"),
        ),
        sa.CheckConstraint("mode IN ('live', 'replay')", name=op.f("ck_scans_mode_allowed")),
        sa.CheckConstraint(
            "origin IN ('extension_click', 'interstitial', 'manual', 'api', 'collector', 'replay')",
            name=op.f("ck_scans_origin_allowed"),
        ),
        sa.CheckConstraint("scheme IN ('http', 'https')", name=op.f("ck_scans_scheme_allowed")),
        sa.CheckConstraint(
            "status IN ('queued', 'final', 'cached', 'failed')",
            name=op.f("ck_scans_status_allowed"),
        ),
        sa.CheckConstraint(
            "(depth = 1) = (parent_scan_id IS NOT NULL)", name=op.f("ck_scans_depth_matches_parent")
        ),
        sa.CheckConstraint("depth IN (0, 1)", name=op.f("ck_scans_depth_allowed")),
        sa.ForeignKeyConstraint(
            ["cached_from_scan_id"], ["scans.id"], name=op.f("fk_scans_cached_from_scan_id_scans")
        ),
        sa.ForeignKeyConstraint(
            ["experiment_id"], ["experiments.id"], name=op.f("fk_scans_experiment_id_experiments")
        ),
        sa.ForeignKeyConstraint(
            ["ground_truth_id"],
            ["ground_truth.id"],
            name=op.f("fk_scans_ground_truth_id_ground_truth"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_scan_id"], ["scans.id"], name=op.f("fk_scans_parent_scan_id_scans")
        ),
        sa.ForeignKeyConstraint(
            ["replay_of_scan_id"], ["scans.id"], name=op.f("fk_scans_replay_of_scan_id_scans")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshots.id"], name=op.f("fk_scans_snapshot_id_snapshots")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scans")),
    )
    op.create_index(op.f("ix_scans_created_at"), "scans", ["created_at"])
    op.create_index(op.f("ix_scans_registrable_domain"), "scans", ["registrable_domain"])

    # scans and snapshots point to each other, so this key needs both tables.
    op.create_foreign_key(
        op.f("fk_snapshots_created_by_scan_id_scans"),
        "snapshots",
        "scans",
        ["created_by_scan_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Reports of users that a verdict was wrong.
    op.create_table(
        "feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("reported_label", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("review_status", sa.Text(), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(review_status = 'new') = (reviewed_at IS NULL)",
            name=op.f("ck_feedback_review_status_matches_time"),
        ),
        sa.CheckConstraint(
            "reported_label IN ('phishing', 'legit')",
            name=op.f("ck_feedback_reported_label_allowed"),
        ),
        sa.CheckConstraint(
            "review_status IN ('new', 'accepted', 'rejected')",
            name=op.f("ck_feedback_review_status_allowed"),
        ),
        sa.CheckConstraint("char_length(comment) <= 1000", name=op.f("ck_feedback_comment_length")),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["admins.id"], name=op.f("fk_feedback_reviewed_by_admins")
        ),
        sa.ForeignKeyConstraint(
            ["scan_id"], ["scans.id"], name=op.f("fk_feedback_scan_id_scans"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feedback")),
    )

    # Results of layers, one per layer in a scan.
    op.create_table(
        "layer_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("contract_version", sa.Text(), nullable=False),
        sa.Column("layer_id", sa.Text(), nullable=False),
        sa.Column("layer_version", sa.Text(), nullable=False),
        sa.Column(
            "artifact_versions",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("skip_reason", sa.Text(), nullable=True),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column("reasons", postgresql.JSONB(), nullable=False),
        sa.Column("features", postgresql.JSONB(), nullable=False),
        sa.Column("final_url_full", sa.Text(), nullable=True),
        sa.Column("final_url_redacted", sa.Text(), nullable=True),
        sa.Column("produced", postgresql.JSONB(), nullable=True),
        sa.Column("evidence_key", sa.Text(), nullable=True),
        sa.Column("error", postgresql.JSONB(), nullable=True),
        sa.Column("late", sa.Boolean(), nullable=False),
        sa.Column("partial", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(status = 'skipped') = (skip_reason IS NOT NULL)",
            name=op.f("ck_layer_results_skip_reason_matches_status"),
        ),
        sa.CheckConstraint(
            "error IS NULL OR status = 'error'", name=op.f("ck_layer_results_error_only_when_error")
        ),
        sa.CheckConstraint(
            "score IS NULL OR status = 'ok'", name=op.f("ck_layer_results_score_only_when_ok")
        ),
        sa.CheckConstraint(
            "skip_reason IN ('disabled', 'dependency_failed', 'deadline_passed', 'not_applicable')",
            name=op.f("ck_layer_results_skip_reason_allowed"),
        ),
        sa.CheckConstraint(
            "source IN ('layer', 'aggregator')", name=op.f("ck_layer_results_source_allowed")
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'error', 'timeout', 'skipped')",
            name=op.f("ck_layer_results_status_allowed"),
        ),
        sa.CheckConstraint(
            "finished_at >= started_at", name=op.f("ck_layer_results_finished_after_started")
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name=op.f("ck_layer_results_latency_ms_not_negative")
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 100", name=op.f("ck_layer_results_score_range")
        ),
        sa.ForeignKeyConstraint(
            ["scan_id"],
            ["scans.id"],
            name=op.f("fk_layer_results_scan_id_scans"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_layer_results")),
        sa.UniqueConstraint("scan_id", "layer_id", name=op.f("uq_layer_results_scan_id_layer_id")),
    )
    op.create_index(
        op.f("ix_layer_results_layer_id_status"),
        "layer_results",
        ["layer_id", "status"],
    )

    # Verdicts of judges. NULLS NOT DISTINCT makes two verdicts without a judge duplicates; the
    # partial index allows one decisive verdict per scan.
    op.create_table(
        "verdicts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("contract_version", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("judge_id", sa.Text(), nullable=True),
        sa.Column("judge_version", sa.Text(), nullable=True),
        sa.Column("input_mode", sa.Text(), nullable=True),
        sa.Column("is_decisive", sa.Boolean(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("risk", sa.Double(), nullable=True),
        sa.Column(
            "layer_scores",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column(
            "missing_layers",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column("navigation", postgresql.JSONB(), nullable=True),
        sa.Column("judge_input", sa.Text(), nullable=True),
        sa.Column(
            "judge_raw_output",
            postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column("tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "input_mode IN ('T1', 'T2', 'T3')", name=op.f("ck_verdicts_input_mode_allowed")
        ),
        sa.CheckConstraint(
            "num_nulls(judge_id, judge_version, input_mode) IN (0, 3)",
            name=op.f("ck_verdicts_judge_complete_or_empty"),
        ),
        sa.CheckConstraint(
            "source <> 'allowlist' OR (judge_id IS NULL AND risk IS NULL)",
            name=op.f("ck_verdicts_allowlist_source_without_judge"),
        ),
        sa.CheckConstraint(
            "source <> 'cache' OR risk IS NOT NULL", name=op.f("ck_verdicts_cache_source_has_risk")
        ),
        sa.CheckConstraint(
            "source <> 'layers' OR (judge_id IS NOT NULL AND judge_version IS NOT NULL "
            "AND input_mode IS NOT NULL AND risk IS NOT NULL)",
            name=op.f("ck_verdicts_layers_source_complete"),
        ),
        sa.CheckConstraint(
            "source IN ('layers', 'cache', 'allowlist')", name=op.f("ck_verdicts_source_allowed")
        ),
        sa.CheckConstraint(
            "verdict IN ('ALLOW', 'WARN', 'BLOCK')", name=op.f("ck_verdicts_verdict_allowed")
        ),
        sa.CheckConstraint("latency_ms >= 0", name=op.f("ck_verdicts_latency_ms_not_negative")),
        sa.CheckConstraint("risk >= 0 AND risk <= 100", name=op.f("ck_verdicts_risk_range")),
        sa.CheckConstraint("tokens >= 0", name=op.f("ck_verdicts_tokens_not_negative")),
        sa.ForeignKeyConstraint(
            ["scan_id"], ["scans.id"], name=op.f("fk_verdicts_scan_id_scans"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verdicts")),
        sa.UniqueConstraint(
            "scan_id",
            "judge_id",
            "input_mode",
            name=op.f("uq_verdicts_scan_id_judge_id_input_mode"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        op.f("ix_verdicts_scan_id_is_decisive"),
        "verdicts",
        ["scan_id", "is_decisive"],
    )
    op.create_index(
        "uq_verdicts_decisive_scan_id",
        "verdicts",
        ["scan_id"],
        unique=True,
        postgresql_where=sa.text("is_decisive"),
    )


#### Removes everything upgrade created, together with the data.
#### Needs the connection opened by env.py and a database with this schema.
#### Drops the key between snapshots and scans, then the tables in reverse order.
#### Returns nothing.
def downgrade() -> None:
    # Without this key the tables can be dropped one by one; each takes its indexes along.
    op.drop_constraint(
        op.f("fk_snapshots_created_by_scan_id_scans"), "snapshots", type_="foreignkey"
    )
    op.drop_table("verdicts")
    op.drop_table("layer_results")
    op.drop_table("feedback")
    op.drop_table("scans")
    op.drop_table("system_settings")
    op.drop_table("layer_settings")
    op.drop_table("experiments")
    op.drop_table("dataset_items")
    op.drop_table("calibration_maps")
    op.drop_table("admin_audit_log")
    op.drop_table("snapshots")
    op.drop_table("ground_truth")
    op.drop_table("datasets")
    op.drop_table("admins")
