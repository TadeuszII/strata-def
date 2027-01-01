import asyncio
import uuid


##### Scans running in this process, each with an event that wakes up the clients waiting for its
##### end. Holds no results: those are in the database. Lives in app.state.
class RunningScans:
    #### Prepares an empty set of running scans.
    #### Needs nothing.
    #### Returns nothing.
    def __init__(self) -> None:
        ## Event of each running scan by scan id; set when the scan ends.
        self._finished: dict[uuid.UUID, asyncio.Event] = {}

    #### Gives the number of running scans.
    #### Needs nothing.
    #### Returns the number, 0 or more.
    def __len__(self) -> int:
        return len(self._finished)

    #### Tells whether a scan is running in this process.
    #### Needs scan_id: id of the scan.
    #### Returns True while the scan runs, False for an ended or unknown one.
    def __contains__(self, scan_id: uuid.UUID) -> bool:
        return scan_id in self._finished

    #### Registers a scan as running.
    #### Needs scan_id: id of the new scan.
    #### Returns nothing.
    def add(self, scan_id: uuid.UUID) -> None:
        self._finished[scan_id] = asyncio.Event()

    #### Removes a scan and wakes up the clients waiting for it.
    #### Needs scan_id: id of a running scan.
    #### Returns nothing.
    def finish(self, scan_id: uuid.UUID) -> None:
        self._finished.pop(scan_id).set()

    #### Waits until a scan ends, at most a given time.
    #### Needs scan_id: id of the scan; timeout_s: longest wait, in seconds.
    #### Returns at once for a scan that is not running; running out of time is not an error.
    #### Returns nothing; the caller checks afterwards whether the scan is still running.
    async def wait_finished(self, scan_id: uuid.UUID, timeout_s: float) -> None:
        ## Event of the scan, or None when it is not running.
        finished = self._finished.get(scan_id)
        ### The scan is not running: nothing to wait for.
        if finished is None:
            return
        ### Wait for the end of the scan within the time limit.
        try:
            async with asyncio.timeout(timeout_s):
                await finished.wait()
        ### The time ran out first: the scan is still running.
        except TimeoutError:
            pass
