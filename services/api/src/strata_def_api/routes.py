import asyncio
import logging
import uuid
from collections.abc import Coroutine
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, status
from strata_def_aggregator.orchestrator import Judge, LayerEntry, run_scan
from strata_def_contracts import LayerInput, Origin, Verdict
from strata_def_core.local_address import is_local_target
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings

from strata_def_api.models import ScanAccepted, ScanRequest, ScanState
from strata_def_api.settings import ApiSettings
from strata_def_api.store import ScanStore

## Logger of the API; records only scan ids and errors, never client addresses.
logger = logging.getLogger(__name__)

## Endpoints of the API; create_app attaches them to the application.
router = APIRouter()


#### Starts a scan of an address and answers at once with its id.
#### Needs scan_request: body with the address and origin; request: the HTTP request, whose
#### app.state holds the layers, judge, settings, scan store and running tasks.
#### Checks the address and builds the scan input, registers the scan as "queued" and runs it
#### in a background task. A rejected address ends the request with 422.
#### Returns the ScanAccepted with the scan id (HTTP 202).
@router.post("/scan", status_code=status.HTTP_202_ACCEPTED)
async def start_scan(scan_request: ScanRequest, request: Request) -> ScanAccepted:
    ## State of the application.
    state = request.app.state
    ## Input of the new scan.
    layer_input = _checked_layer_input(scan_request, state.api_settings, state.scan_settings)
    state.store.add(layer_input.scan_id)
    _start_in_background(
        request.app, _run_and_store(layer_input, state.layers, state.judge, state.store)
    )
    return ScanAccepted(scan_id=layer_input.scan_id)


#### Gives the current state of a scan, optionally waiting for its end.
#### Needs scan_id: id of the scan (a value that is not a UUID gives 422); request: the HTTP
#### request with the scan store and scan settings in app.state; wait: whether to wait until
#### the scan ends, at most scan_timeout_s.
#### Finds the scan (unknown id gives 404), waits on its finished event when asked, then
#### reads the status and verdict.
#### Returns the ScanState; "queued" when the scan did not end in time.
@router.get("/scan/{scan_id}")
async def get_scan(scan_id: uuid.UUID, request: Request, wait: bool = False) -> ScanState:
    ## State of the application.
    state = request.app.state
    ## Record of the scan, or None for an unknown id.
    record = state.store.get(scan_id)
    ### No scan has this id: 404.
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found.")
    ### The client asked to wait for the verdict.
    if wait:
        await record.wait_finished(state.scan_settings.scan_timeout_s)
    return ScanState(scan_id=scan_id, status=record.status, verdict=record.verdict)


#### Tells the browser extension that the backend works.
#### Needs nothing.
#### Returns {"status": "ok"}.
@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


#### Checks the requested address and builds the scan input from it.
#### Needs scan_request: body with the address and origin; api_settings: length limit and
#### research layers; scan_settings: scan time budget.
#### Rejects, in order, an address longer than the limit, one parse_url cannot decompose
#### (including a scheme other than http/https) and a local address; disables the research
#### layers for origin "collector".
#### Raises HTTPException 422 with a short message for a rejected address.
#### Returns the LayerInput.
def _checked_layer_input(
    scan_request: ScanRequest, api_settings: ApiSettings, scan_settings: ScanSettings
) -> LayerInput:
    ### The address is longer than allowed: reject before parsing it.
    if len(scan_request.url) > api_settings.max_url_length:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The address is too long (at most {api_settings.max_url_length} characters).",
        )
    ## Where the request came from, in the contract form.
    origin = Origin(scan_request.origin)
    ### Decompose the address and build the input.
    try:
        ## Input of the scan.
        layer_input = build_layer_input(
            scan_request.url,
            origin,
            scan_settings,
            disabled_layers=_disabled_layers(origin, api_settings),
        )
    ### The address cannot be decomposed or is not http(s): reject without technical details.
    except ValueError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The address is not a valid http or https address.",
        ) from None
    ### The address points to the user's machine or local network: never scanned.
    if is_local_target(layer_input.target):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Local addresses (this computer or the local network) are not checked.",
        )
    return layer_input


#### Picks the layers disabled for a scan by its origin.
#### Needs origin: where the request came from; api_settings: research layers.
#### Research scans of the collector run without the research layers (the blocklist would
#### know the answers); other scans run every layer.
#### Returns the layer ids to disable.
def _disabled_layers(origin: Origin, api_settings: ApiSettings) -> tuple[str, ...]:
    ### A research scan of the collector: disable the research layers.
    if origin is Origin.COLLECTOR:
        return api_settings.research_disabled_layers
    ### Any other scan: nothing is disabled.
    else:
        return ()


#### Runs a scan to its end and stores the verdict.
#### Needs layer_input: input of the scan; layers: the layers to run; judge: the judge;
#### store: the scan store with the scan already registered.
#### Runs the orchestrator; an unexpected exception is logged with the scan id and counts as
#### a scan without a verdict. Cancellation at shutdown passes through.
#### Returns nothing; the store holds the result.
async def _run_and_store(
    layer_input: LayerInput, layers: list[LayerEntry], judge: Judge, store: ScanStore
) -> None:
    ## Verdict of the scan, or None when no verdict was given.
    verdict: Verdict | None = None
    ### Run the scan.
    try:
        verdict = (await run_scan(layer_input, layers, judge)).verdict
    ### The orchestrator or the judge failed: the scan ends without a verdict.
    except Exception:
        logger.exception("scan %s failed", layer_input.scan_id)
    store.finish(layer_input.scan_id, verdict)


#### Starts a coroutine as a background task of the application.
#### Needs app: the application, whose state.scan_tasks keeps running tasks; coro: the
#### coroutine to run.
#### Keeps a reference to the task until it ends, so it is not garbage-collected midway.
#### Returns nothing.
def _start_in_background(app: FastAPI, coro: Coroutine[Any, Any, None]) -> None:
    ## Running tasks of the application.
    tasks: set[asyncio.Task[None]] = app.state.scan_tasks
    ## Task running the coroutine.
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
