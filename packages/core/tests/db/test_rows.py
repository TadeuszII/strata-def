import secrets
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from strata_def_core.db import (
    AdminAuditLog,
    CalibrationMap,
    Feedback,
    GroundTruth,
    LayerResultRow,
    Scan,
    Snapshot,
    VerdictRow,
)

pytestmark = pytest.mark.db


#### Checks that a layer has at most one result in a scan.
#### Needs rows: writer of test rows.
#### Repeats the layer in the same scan, then uses another layer and another scan.
#### Returns nothing.
def test_second_result_of_a_layer_is_refused_s_db1(rows: Any):
    ## Scan with one result of the layer url_brand.
    scan = rows.add(Scan)
    rows.add(LayerResultRow, scan_id=scan.id, layer_id="url_brand")

    assert (
        rows.refused_by(LayerResultRow, scan_id=scan.id, layer_id="url_brand")
        == "uq_layer_results_scan_id_layer_id"
    )
    assert rows.refused_by(LayerResultRow, scan_id=scan.id, layer_id="url_lexical") is None
    assert rows.refused_by(LayerResultRow, layer_id="url_brand") is None


#### Checks that the same address can be scanned twice at the same moment.
#### Needs rows: writer of test rows.
#### Writes two scans that differ only in their ids.
#### Returns nothing.
def test_same_address_and_moment_is_accepted_s_db3(rows: Any):
    ## Two scans with equal addresses and creation moments.
    first, second = rows.add(Scan), rows.add(Scan)

    assert first.id != second.id
    assert (first.url_full, first.created_at) == (second.url_full, second.created_at)


#### Checks that a scan has one decisive verdict and any number of shadow verdicts.
#### Needs rows: writer of test rows.
#### Adds a second judge once as decisive and once in shadow mode.
#### Returns nothing.
def test_only_one_verdict_is_decisive(rows: Any):
    ## Scan with a decisive verdict.
    scan = rows.add(Scan)
    rows.add(VerdictRow, scan_id=scan.id, judge_id="weights", is_decisive=True)

    assert (
        rows.refused_by(VerdictRow, scan_id=scan.id, judge_id="meta_model", is_decisive=True)
        == "uq_verdicts_decisive_scan_id"
    )
    assert (
        rows.refused_by(VerdictRow, scan_id=scan.id, judge_id="meta_model", is_decisive=False)
        is None
    )


#### Checks that a scan has at most one verdict without a judge.
#### Needs rows: writer of test rows.
#### Makes the second verdict a shadow one, so only the rule about judges can refuse it.
#### Returns nothing.
def test_second_verdict_without_judge_is_refused(rows: Any):
    ## Values of a verdict from the allowlist.
    allowlist = {
        "source": "allowlist",
        "judge_id": None,
        "judge_version": None,
        "input_mode": None,
        "risk": None,
    }
    ## Scan decided by the allowlist.
    scan = rows.add(Scan)
    rows.add(VerdictRow, scan_id=scan.id, is_decisive=True, **allowlist)

    assert (
        rows.refused_by(VerdictRow, scan_id=scan.id, is_decisive=False, **allowlist)
        == "uq_verdicts_scan_id_judge_id_input_mode"
    )


#### Checks what happens to related rows when a scan is deleted.
#### Needs rows: writer of test rows; session: session of the test.
#### Gives the scan a result, a verdict, a report and a snapshot, then deletes the scan.
#### Returns nothing.
def test_deleting_a_scan_removes_its_rows_and_keeps_the_snapshot(rows: Any, session: Session):
    ## Id of the scan to delete.
    scan_id = rows.add(Scan).id
    ## Id of the snapshot made by the scan.
    snapshot_id = rows.add(Snapshot, created_by_scan_id=scan_id).id
    ### Give the scan one row in each table that belongs to it.
    for model in (LayerResultRow, VerdictRow, Feedback):
        rows.add(model, scan_id=scan_id)

    session.execute(delete(Scan).where(Scan.id == scan_id))

    ### Check that the rows disappeared with the scan.
    for model in (LayerResultRow, VerdictRow, Feedback):
        assert session.scalar(select(func.count()).select_from(model)) == 0
    ## Link of the snapshot to its scan, one row when the snapshot still exists.
    links = session.execute(
        select(Snapshot.created_by_scan_id).where(Snapshot.id == snapshot_id)
    ).all()
    assert links == [(None,)]


#### Checks that a scan used by another scan cannot be deleted.
#### Needs rows: writer of test rows; session: session of the test; values: columns of the other
#### scan; link: its column that points to the first scan; constraint: name of the foreign key.
#### Returns nothing.
@pytest.mark.parametrize(
    ("values", "link", "constraint"),
    [
        ({"depth": 1}, "parent_scan_id", "fk_scans_parent_scan_id_scans"),
        ({"mode": "replay"}, "replay_of_scan_id", "fk_scans_replay_of_scan_id_scans"),
    ],
)
def test_deleting_a_used_scan_is_refused(
    rows: Any, session: Session, values: dict[str, Any], link: str, constraint: str
):
    ## Id of the scan the other one points to.
    scan_id = rows.add(Scan).id
    rows.add(Scan, **values, **{link: scan_id})

    with pytest.raises(IntegrityError) as error, session.begin_nested():
        session.execute(delete(Scan).where(Scan.id == scan_id))

    assert error.value.orig.diag.constraint_name == constraint


#### Checks that one source lists an address only once.
#### Needs rows: writer of test rows.
#### Repeats the address for the same source and for another one.
#### Returns nothing.
def test_duplicate_address_of_a_source_is_refused(rows: Any):
    ## Address listed by both sources.
    url = "https://example.com/same"
    rows.add(GroundTruth, url=url, label_source="source_a")

    assert (
        rows.refused_by(GroundTruth, url=url, label_source="source_a")
        == "uq_ground_truth_label_source_url"
    )
    assert rows.refused_by(GroundTruth, url=url, label_source="source_b") is None


#### Checks that one source lists a domain only once.
#### Needs rows: writer of test rows.
#### Repeats the domain for the same source and for another one; an address in that domain is a
#### separate entry.
#### Returns nothing.
def test_duplicate_domain_of_a_source_is_refused(rows: Any):
    ## Values of an entry that labels a whole domain.
    domain = {
        "granularity": "domain",
        "url": None,
        "url_redacted": None,
        "registrable_domain": "example.com",
    }
    rows.add(GroundTruth, label_source="source_a", **domain)

    assert (
        rows.refused_by(GroundTruth, label_source="source_a", **domain)
        == "uq_ground_truth_label_source_domain"
    )
    assert rows.refused_by(GroundTruth, label_source="source_b", **domain) is None
    assert rows.refused_by(GroundTruth, label_source="source_a") is None


#### Checks that a very long address fits into the table and its index.
#### Needs rows: writer of test rows.
#### Uses 5000 random characters, because PostgreSQL could compress a repeated text below the
#### limit of an index entry.
#### Returns nothing.
def test_address_of_5000_random_characters_is_accepted(rows: Any):
    ## Random address of exactly 5000 characters.
    url = ("https://example.com/" + secrets.token_urlsafe(5000))[:5000]

    assert len(url) == 5000
    assert rows.refused_by(GroundTruth, url=url) is None


#### Checks that a layer version has at most one active calibration map.
#### Needs rows: writer of test rows.
#### Adds a second map as active, as inactive and as active for another version.
#### Returns nothing.
def test_second_active_calibration_map_is_refused(rows: Any):
    rows.add(CalibrationMap, active=True)

    assert rows.refused_by(CalibrationMap, active=True) == "uq_calibration_maps_active_layer"
    assert rows.refused_by(CalibrationMap, active=False) is None
    assert rows.refused_by(CalibrationMap, active=True, layer_version="2.0.0") is None


#### Checks that None in a JSON column becomes SQL NULL, not the JSON value null.
#### Needs rows: writer of test rows; session: session of the test.
#### Sets one JSON column to None, leaves another one out and asks PostgreSQL about both.
#### Returns nothing.
def test_none_in_a_json_column_is_stored_as_null(rows: Any, session: Session):
    rows.add(AdminAuditLog, old_value=None)

    assert session.execute(
        text("SELECT old_value IS NULL, new_value IS NULL FROM admin_audit_log")
    ).all() == [(True, True)]
