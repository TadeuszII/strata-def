from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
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
from strata_def_core.db import (
    Base,
    CalibrationMap,
    DatasetItem,
    Feedback,
    GroundTruth,
    LayerResultRow,
    Scan,
    Snapshot,
    VerdictRow,
)
from strata_def_core.ids import new_uuid7

pytestmark = pytest.mark.db

## Fixed moment used in the rows.
MOMENT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

## Values of a verdict without a judge.
NO_JUDGE = {"judge_id": None, "judge_version": None, "input_mode": None}

## Values of a verdict with a complete judge.
FULL_JUDGE = {"judge_id": "weights", "judge_version": "1.0.0", "input_mode": "T1"}

## Values that turn a verdict into one from the allowlist.
ALLOWLIST = NO_JUDGE | {"source": "allowlist", "risk": None}


#### Creates a scan for a row that must point to one.
#### Needs rows: writer of test rows.
#### Returns the id of the new scan.
def _scan_id(rows: Any) -> Any:
    return rows.add(Scan).id


## Rows the database must refuse: name of the CHECK, class of the row and the wrong values. The
## other columns are valid, so only the named CHECK can refuse the row. A CHECK is tested before
## foreign keys, so a random id is enough where a row points to another one.
REFUSED = [
    ("ck_scans_depth_allowed", Scan, {"depth": 2}),
    ("ck_scans_depth_allowed", Scan, {"depth": -1}),
    ("ck_scans_depth_matches_parent", Scan, {"depth": 1}),
    ("ck_scans_depth_matches_parent", Scan, {"parent_scan_id": new_uuid7()}),
    ("ck_scans_mode_matches_replay", Scan, {"mode": "replay"}),
    ("ck_scans_mode_matches_replay", Scan, {"replay_of_scan_id": new_uuid7()}),
    ("ck_scans_status_matches_cache", Scan, {"status": "cached", "final_at": MOMENT}),
    ("ck_scans_status_matches_cache", Scan, {"cached_from_scan_id": new_uuid7()}),
    ("ck_scans_status_matches_final_at", Scan, {"status": "final"}),
    ("ck_scans_status_matches_final_at", Scan, {"final_at": MOMENT}),
    ("ck_scans_origin_allowed", Scan, {"origin": "unknown"}),
    ("ck_scans_mode_allowed", Scan, {"mode": "unknown"}),
    ("ck_scans_scheme_allowed", Scan, {"scheme": "ftp"}),
    ("ck_scans_status_allowed", Scan, {"status": "unknown", "final_at": MOMENT}),
    ("ck_layer_results_score_range", LayerResultRow, {"score": -0.1}),
    ("ck_layer_results_score_range", LayerResultRow, {"score": 100.1}),
    ("ck_layer_results_score_range", LayerResultRow, {"score": float("nan")}),
    ("ck_layer_results_score_only_when_ok", LayerResultRow, {"status": "timeout", "score": 0.0}),
    ("ck_layer_results_skip_reason_matches_status", LayerResultRow, {"status": "skipped"}),
    ("ck_layer_results_skip_reason_matches_status", LayerResultRow, {"skip_reason": "disabled"}),
    ("ck_layer_results_error_only_when_error", LayerResultRow, {"error": "connection lost"}),
    (
        "ck_layer_results_finished_after_started",
        LayerResultRow,
        {"finished_at": MOMENT - timedelta(microseconds=1)},
    ),
    ("ck_layer_results_latency_ms_not_negative", LayerResultRow, {"latency_ms": -1}),
    ("ck_layer_results_source_allowed", LayerResultRow, {"source": "unknown"}),
    ("ck_layer_results_status_allowed", LayerResultRow, {"status": "unknown"}),
    (
        "ck_layer_results_skip_reason_allowed",
        LayerResultRow,
        {"status": "skipped", "skip_reason": "unknown"},
    ),
    ("ck_verdicts_layers_source_complete", VerdictRow, NO_JUDGE),
    ("ck_verdicts_layers_source_complete", VerdictRow, {"risk": None}),
    ("ck_verdicts_cache_source_has_risk", VerdictRow, {"source": "cache", "risk": None}),
    (
        "ck_verdicts_allowlist_source_without_judge",
        VerdictRow,
        ALLOWLIST | FULL_JUDGE,
    ),
    ("ck_verdicts_allowlist_source_without_judge", VerdictRow, ALLOWLIST | {"risk": 0.0}),
    (
        "ck_verdicts_judge_complete_or_empty",
        VerdictRow,
        ALLOWLIST | {"judge_version": "1.0.0"},
    ),
    ("ck_verdicts_judge_complete_or_empty", VerdictRow, ALLOWLIST | {"input_mode": "T1"}),
    (
        "ck_verdicts_judge_complete_or_empty",
        VerdictRow,
        NO_JUDGE | {"source": "cache", "judge_id": "weights"},
    ),
    ("ck_verdicts_risk_range", VerdictRow, {"risk": -0.1}),
    ("ck_verdicts_risk_range", VerdictRow, {"risk": 100.1}),
    ("ck_verdicts_tokens_not_negative", VerdictRow, {"tokens": -1}),
    ("ck_verdicts_latency_ms_not_negative", VerdictRow, {"latency_ms": -1}),
    ("ck_verdicts_source_allowed", VerdictRow, {"source": "unknown"}),
    ("ck_verdicts_input_mode_allowed", VerdictRow, {"input_mode": "T4"}),
    ("ck_verdicts_verdict_allowed", VerdictRow, {"verdict": "allow"}),
    ("ck_snapshots_import_dataset_matches_source", Snapshot, {"source": "import"}),
    ("ck_snapshots_import_dataset_matches_source", Snapshot, {"import_dataset": "set_a"}),
    ("ck_snapshots_source_allowed", Snapshot, {"source": "unknown"}),
    ("ck_snapshots_egress_allowed", Snapshot, {"egress": "office"}),
    ("ck_feedback_comment_length", Feedback, {"comment": "ą" * 1001}),
    ("ck_feedback_review_status_matches_time", Feedback, {"review_status": "accepted"}),
    ("ck_feedback_review_status_matches_time", Feedback, {"reviewed_at": MOMENT}),
    ("ck_feedback_reported_label_allowed", Feedback, {"reported_label": "unknown"}),
    (
        "ck_feedback_review_status_allowed",
        Feedback,
        {"review_status": "unknown", "reviewed_at": MOMENT},
    ),
    ("ck_ground_truth_url_granularity_has_url", GroundTruth, {"url": None}),
    ("ck_ground_truth_url_granularity_has_url", GroundTruth, {"url_redacted": None}),
    ("ck_ground_truth_granularity_allowed", GroundTruth, {"granularity": "unknown"}),
    ("ck_ground_truth_label_allowed", GroundTruth, {"label": "unknown"}),
    ("ck_dataset_items_split_allowed", DatasetItem, {"split": "unknown"}),
    ("ck_calibration_maps_method_allowed", CalibrationMap, {"method": "unknown"}),
]

## Rows the database must accept: class of the row and the values, among them the limits of every
## range and every allowed value that does not come from an enum of the contract.
ACCEPTED = [
    (Scan, {"depth": 1, "parent_scan_id": _scan_id}),
    (Scan, {"mode": "replay", "replay_of_scan_id": _scan_id}),
    (Scan, {"status": "queued", "final_at": None}),
    (Scan, {"status": "final", "final_at": MOMENT}),
    (Scan, {"status": "failed", "final_at": MOMENT}),
    (Scan, {"status": "cached", "final_at": MOMENT, "cached_from_scan_id": _scan_id}),
    (Scan, {"scheme": "http"}),
    (Scan, {"scheme": "https"}),
    (LayerResultRow, {"score": 0.0}),
    (LayerResultRow, {"score": 100.0}),
    (LayerResultRow, {"score": None}),
    (LayerResultRow, {"status": "skipped", "skip_reason": "disabled"}),
    (LayerResultRow, {"status": "error", "error": "connection lost"}),
    (LayerResultRow, {"status": "error", "error": None}),
    (LayerResultRow, {"finished_at": MOMENT, "latency_ms": 0}),
    (VerdictRow, {"risk": 0.0, "tokens": 0, "latency_ms": 0}),
    (VerdictRow, {"risk": 100.0, "tokens": None, "latency_ms": None}),
    (VerdictRow, FULL_JUDGE | {"source": "cache"}),
    (VerdictRow, NO_JUDGE | {"source": "cache"}),
    (VerdictRow, ALLOWLIST),
    (Snapshot, {"source": "scraper", "egress": "home"}),
    (Snapshot, {"source": "import", "import_dataset": "set_a", "egress": "vpn"}),
    (Snapshot, {"egress": None}),
    (Feedback, {"comment": "ą" * 1000, "reported_label": "phishing"}),
    (Feedback, {"comment": None, "reported_label": "legit"}),
    (Feedback, {"review_status": "accepted", "reviewed_at": MOMENT}),
    (Feedback, {"review_status": "rejected", "reviewed_at": MOMENT}),
    (GroundTruth, {"granularity": "url", "label": "phishing"}),
    (GroundTruth, {"granularity": "domain", "label": "legit", "url": None, "url_redacted": None}),
    (DatasetItem, {"split": "train"}),
    (DatasetItem, {"split": "validation"}),
    (DatasetItem, {"split": "test"}),
    (CalibrationMap, {"method": "platt"}),
    (CalibrationMap, {"method": "isotonic"}),
]

## Every value of every contract enum stored in the database, with the columns that value needs.
ENUM_VALUES = [
    *((Scan, {"origin": value}) for value in Origin),
    *(
        (Scan, {"mode": value} | ({"replay_of_scan_id": _scan_id} if value == "replay" else {}))
        for value in Mode
    ),
    *((LayerResultRow, {"source": value}) for value in ResultSource),
    *(
        (
            LayerResultRow,
            {"status": value} | ({"skip_reason": "disabled"} if value == "skipped" else {}),
        )
        for value in Status
    ),
    *((LayerResultRow, {"status": "skipped", "skip_reason": value}) for value in SkipReason),
    *(
        (VerdictRow, (ALLOWLIST if value == "allowlist" else {}) | {"source": value})
        for value in VerdictSource
    ),
    *((VerdictRow, {"input_mode": value}) for value in JudgeInputMode),
    *((VerdictRow, {"verdict": value}) for value in VerdictValue),
]


#### Checks that a row with one wrong value is refused by the CHECK meant for it.
#### Needs rows: writer of test rows; constraint: name of the CHECK; model and values: the row.
#### Returns nothing.
@pytest.mark.parametrize(("constraint", "model", "values"), REFUSED)
def test_wrong_value_is_refused_s_db11(
    rows: Any, constraint: str, model: type[Base], values: dict[str, Any]
):
    assert rows.refused_by(model, **values) == constraint


#### Checks that a correct row passes all CHECKs.
#### Needs rows: writer of test rows; model and values: the row.
#### Returns nothing.
@pytest.mark.parametrize(("model", "values"), ACCEPTED)
def test_correct_value_is_accepted_s_db11(rows: Any, model: type[Base], values: dict[str, Any]):
    assert rows.refused_by(model, **values) is None


#### Checks that the database accepts every value the contract can produce.
#### Needs rows: writer of test rows; model and values: the row with the enum value.
#### Returns nothing.
@pytest.mark.parametrize(("model", "values"), ENUM_VALUES)
def test_contract_enum_value_is_accepted(rows: Any, model: type[Base], values: dict[str, Any]):
    assert rows.refused_by(model, **values) is None


#### Checks that no CHECK of the schema is left without a refused row in this file.
#### Needs engine: engine of the migrated database.
#### Compares the names in REFUSED with the CHECK constraints in PostgreSQL.
#### Returns nothing.
def test_every_check_is_covered_s_db11(engine: Engine):
    with engine.connect() as connection:
        ## Names of all CHECK constraints in the database.
        names = set(
            connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
                )
            ).scalars()
        )

    assert {constraint for constraint, _, _ in REFUSED} == names
