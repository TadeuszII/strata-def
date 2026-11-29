from typing import Literal

from pydantic import UUID7, BaseModel
from strata_def_contracts import Verdict

## Origins a client may send; "replay" is left out, because it is an internal evaluation mode.
RequestOrigin = Literal["extension_click", "interstitial", "manual", "api", "collector"]

## Status of a scan seen by the client: waiting for the verdict, decided, or failed without a
## verdict.
ScanStatus = Literal["queued", "final", "failed"]


##### Body of POST /scan: the address to check and where the request came from.
class ScanRequest(BaseModel):
    ## Address to scan, absolute http(s).
    url: str
    ## Where the request came from; "api" when the client does not say.
    origin: RequestOrigin = "api"


##### Answer of POST /scan: the id under which the scan result can be read.
class ScanAccepted(BaseModel):
    ## Id of the started scan, UUID version 7.
    scan_id: UUID7


##### Answer of GET /scan/{scan_id}: the current status of a scan and its verdict.
class ScanState(BaseModel):
    ## Id of the scan, UUID version 7.
    scan_id: UUID7
    ## Current status of the scan.
    status: ScanStatus
    ## Verdict of the scan; set only when status is "final".
    verdict: Verdict | None = None
