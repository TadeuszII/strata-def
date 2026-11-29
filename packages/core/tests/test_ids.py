import time
import uuid

import pytest
from pydantic import UUID7, TypeAdapter
from strata_def_core.ids import new_scan_id

## Validator of the UUID version 7 type used by the contract fields.
UUID7_ADAPTER = TypeAdapter(UUID7)


#### Checks that new scan ids are UUIDs version 7 with the RFC variant.
#### Needs no parameters.
#### Creates many ids, so random bits spilling into the version or variant field would show,
#### and reads the version and variant of each.
#### Returns nothing.
def test_new_scan_id_is_version_7_rfc_variant():
    ### Check a thousand freshly created ids.
    for _ in range(1000):
        ## Freshly created id.
        scan_id = new_scan_id()

        assert isinstance(scan_id, uuid.UUID)
        assert scan_id.version == 7
        assert scan_id.variant == uuid.RFC_4122


#### Checks that the top 48 bits hold the Unix time in milliseconds.
#### Needs monkeypatch: pytest's attribute patcher.
#### Fixes time.time_ns at a known moment and reads the time field of the id.
#### Returns nothing.
def test_new_scan_id_starts_with_unix_milliseconds(monkeypatch: pytest.MonkeyPatch):
    ## Fixed Unix time in milliseconds.
    unix_ms = 1_794_000_000_123
    monkeypatch.setattr(time, "time_ns", lambda: unix_ms * 1_000_000 + 999_999)

    assert new_scan_id().int >> 80 == unix_ms


#### Checks that ids created in later milliseconds sort higher.
#### Needs monkeypatch: pytest's attribute patcher.
#### Advances a fake time.time_ns by one millisecond between ids and compares them.
#### Returns nothing.
def test_new_scan_ids_increase_across_milliseconds(monkeypatch: pytest.MonkeyPatch):
    ## Fake Unix times in nanoseconds, one millisecond apart.
    moments = iter(n * 1_000_000 for n in range(1_794_000_000_000, 1_794_000_000_050))
    monkeypatch.setattr(time, "time_ns", moments.__next__)

    ## Ids created one after another.
    ids = [new_scan_id() for _ in range(50)]

    assert ids == sorted(ids)
    assert len(set(ids)) == 50


#### Checks that ids created by the real clock in different milliseconds increase.
#### Needs no parameters.
#### Creates two ids with a short pause between them.
#### Returns nothing.
def test_new_scan_ids_increase_with_real_clock():
    ## Id created first.
    first = new_scan_id()
    time.sleep(0.002)
    ## Id created at least two milliseconds later.
    second = new_scan_id()

    assert first < second


#### Checks that a new scan id passes the UUID version 7 validation of the contract.
#### Needs no parameters.
#### Validates the id with pydantic's UUID7 type.
#### Returns nothing.
def test_new_scan_id_passes_contract_uuid7_validation():
    ## Freshly created id.
    scan_id = new_scan_id()

    assert UUID7_ADAPTER.validate_python(scan_id) == scan_id
