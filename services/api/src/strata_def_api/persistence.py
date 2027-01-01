import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from strata_def_contracts import LayerInput
from strata_def_core.db import Scan

from strata_def_api.models import ScanStatus

# This module owns the table scans. Every function works in the session it gets; the caller opens
# and commits the transaction.


#### Saves a new scan with status "queued".
#### Needs session: open session with a transaction; layer_input: input of the scan.
#### Copies the identity of the scan and the parts of its address, and sends the row to the
#### database.
#### Returns nothing.
async def add_scan(session: AsyncSession, layer_input: LayerInput) -> None:
    ## Scanned address in parts.
    target = layer_input.target
    session.add(
        Scan(
            id=layer_input.scan_id,
            parent_scan_id=layer_input.parent_scan_id,
            depth=layer_input.depth,
            replay_of_scan_id=layer_input.replay_of_scan_id,
            origin=layer_input.origin,
            mode=layer_input.mode,
            url_full=target.url,
            url_redacted=target.url_redacted,
            scheme=target.scheme,
            host_ascii=target.host_ascii,
            host_unicode=target.host_unicode,
            registrable_domain=target.registrable_domain,
            suffix=target.suffix,
            status="queued",
            contract_version=layer_input.contract_version,
            created_at=layer_input.created_at,
        )
    )
    await session.flush()


#### Ends one scan.
#### Needs session: open session with a transaction; scan_id: id of the scan; status: "final" or
#### "failed"; final_at: aware moment the scan ended.
#### Changes only a scan that is still "queued", so a scan that has already ended keeps its
#### status, also when the confirmation of its transaction was lost with the connection.
#### Returns nothing.
async def finish_scan(
    session: AsyncSession, scan_id: uuid.UUID, status: ScanStatus, final_at: datetime
) -> None:
    await session.execute(
        update(Scan)
        .where(Scan.id == scan_id, Scan.status == "queued")
        .values(status=status, final_at=final_at)
    )


#### Ends every scan that is still "queued" as "failed".
#### Needs session: open session with a transaction; final_at: aware moment written as the end.
#### Returns the number of changed scans.
async def fail_queued_scans(session: AsyncSession, final_at: datetime) -> int:
    ## Answer of the database to the change.
    result = await session.execute(
        update(Scan).where(Scan.status == "queued").values(status="failed", final_at=final_at)
    )
    return result.rowcount


#### Reads the status of a scan.
#### Needs session: open session; scan_id: id of the scan.
#### Returns the status as stored, or None for an unknown id.
async def read_scan_status(session: AsyncSession, scan_id: uuid.UUID) -> ScanStatus | None:
    return await session.scalar(select(Scan.status).where(Scan.id == scan_id))
