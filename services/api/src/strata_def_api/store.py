import asyncio
import uuid
from dataclasses import dataclass, field

from strata_def_contracts import Verdict

from strata_def_api.models import ScanStatus


##### State of one scan kept in the process: status, verdict and an event set when the scan
##### ends, so waiting clients wake up without polling.
@dataclass
class ScanRecord:
    ## Current status of the scan.
    status: ScanStatus = "queued"
    ## Verdict of the scan; None until it ends, and also when it failed.
    verdict: Verdict | None = None
    ## Event set once the scan ends with status "final" or "failed".
    finished: asyncio.Event = field(default_factory=asyncio.Event)

    #### Waits until the scan ends, at most a given time.
    #### Needs timeout_s: longest wait, in seconds.
    #### Awaits the finished event under asyncio.timeout; running out of time is not an error.
    #### Returns nothing; the caller reads status and verdict afterwards.
    async def wait_finished(self, timeout_s: float) -> None:
        ### Wait for the end of the scan within the time limit.
        try:
            async with asyncio.timeout(timeout_s):
                await self.finished.wait()
        ### The time ran out first: the scan is still queued.
        except TimeoutError:
            pass


##### Scans of this process by scan id; lives in app.state and is lost on restart.
class ScanStore:
    #### Prepares an empty store.
    #### Needs nothing.
    #### Returns nothing.
    def __init__(self) -> None:
        ## Record of each known scan by its id.
        self._records: dict[uuid.UUID, ScanRecord] = {}

    #### Registers a new scan with status "queued".
    #### Needs scan_id: id of the scan.
    #### Returns the new ScanRecord.
    def add(self, scan_id: uuid.UUID) -> ScanRecord:
        ## Record of the new scan.
        record = ScanRecord()
        self._records[scan_id] = record
        return record

    #### Finds the record of a scan.
    #### Needs scan_id: id of the scan.
    #### Returns the ScanRecord, or None for an unknown id.
    def get(self, scan_id: uuid.UUID) -> ScanRecord | None:
        return self._records.get(scan_id)

    #### Stores the end of a scan and wakes up the clients waiting for it.
    #### Needs scan_id: id of a registered scan; verdict: verdict of the scan, or None when no
    #### verdict was given.
    #### Sets status "final" with the verdict, or "failed" when there is none, then sets the
    #### finished event.
    #### Returns nothing.
    def finish(self, scan_id: uuid.UUID, verdict: Verdict | None) -> None:
        ## Record of the ending scan.
        record = self._records[scan_id]
        record.verdict = verdict
        record.status = "final" if verdict is not None else "failed"
        record.finished.set()
