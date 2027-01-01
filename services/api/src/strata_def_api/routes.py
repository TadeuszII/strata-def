import asyncio
import logging
import uuid
from collections.abc import Coroutine
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.datastructures import State
from strata_def_aggregator.orchestrator import ScanOutcome, run_scan
from strata_def_aggregator.persistence import load_verdict, save_outcome
from strata_def_contracts import LayerInput, Origin, Verdict
from strata_def_core.layer_runtime import utc_now
from strata_def_core.local_address import is_local_target
from strata_def_core.scan_input import build_layer_input
from strata_def_core.settings import ScanSettings

from strata_def_api.models import ScanAccepted, ScanRequest, ScanState, ScanStatus
from strata_def_api.persistence import add_scan, finish_scan, read_scan_status
from strata_def_api.settings import ApiSettings

## Logger of the API; records only scan ids and errors, never client addresses.
logger = logging.getLogger(__name__)

## Message of a 422 answer for an address that cannot be scanned.
INVALID_ADDRESS_MESSAGE = "The address is not a valid http or https address."

## Message of a 503 answer; the details are only in the log.
UNAVAILABLE_MESSAGE = "The service is temporarily unavailable. Try again later."

## Endpoints of the API; create_app attaches them to the application.
router = APIRouter()


#### Starts a scan of an address and answers at once with its id.
#### Needs scan_request: body with the address and origin; request: the HTTP request, whose
#### app.state holds the layers, judge, settings, session factory, running scans and tasks.
#### Checks the address and builds the scan input, registers the scan as running, saves it as
#### "queued" and runs it in a background task. A rejected address ends the request with 422; a
#### scan that cannot be saved is not started and ends it with 503.
#### Returns the ScanAccepted with the scan id (HTTP 202).
@router.post("/scan", status_code=status.HTTP_202_ACCEPTED)
async def start_scan(scan_request: ScanRequest, request: Request) -> ScanAccepted:
    ## State of the application.
    state = request.app.state
    ## Input of the new scan.
    layer_input = _checked_layer_input(scan_request, state.api_settings, state.scan_settings)
    ## Id of the new scan.
    scan_id = layer_input.scan_id
    # Registered before the row exists, so no reader can see a queued scan that is not running.
    state.running_scans.add(scan_id)
    ### Save the scan in its own transaction.
    try:
        async with state.sessions.begin() as session:
            await add_scan(session, layer_input)
    ### The scan was not saved: forget it and say that the service does not work.
    except Exception:
        state.running_scans.finish(scan_id)
        logger.exception("scan %s was not saved", scan_id)
        raise _unavailable() from None
    _start_in_background(request.app, _run_and_save(layer_input, state))
    return ScanAccepted(scan_id=scan_id)


#### Gives the current state of a scan, optionally waiting for its end.
#### Needs scan_id: id of the scan (a value that is not a UUID gives 422); request: the HTTP
#### request with the running scans, session factory and scan settings in app.state; wait:
#### whether to wait until the scan ends, at most scan_timeout_s.
#### Waits without a database connection, then reads the scan. An unknown id gives 404 and a
#### database error 503. A "queued" scan that is not running here will never end, so it is
#### reported as "failed".
#### Returns the ScanState; "queued" when the scan did not end in time.
@router.get("/scan/{scan_id}")
async def get_scan(scan_id: uuid.UUID, request: Request, wait: bool = False) -> ScanState:
    ## State of the application.
    state = request.app.state
    ### The client asked to wait for the verdict.
    if wait:
        await state.running_scans.wait_finished(scan_id, state.scan_settings.scan_timeout_s)
    # This check must come before the read. A scan leaves the running ones only after its end is
    # committed, so a scan that is not running here has its final row visible to the read below.
    # In the reverse order a scan ending in between would be read as queued, then found not
    # running and wrongly reported as failed.
    ## Whether the scan still runs in this process.
    running = scan_id in state.running_scans
    ### Read the scan from the database.
    try:
        async with state.sessions() as session:
            ## Stored status, None for an unknown id, and the verdict of a final scan.
            scan_status, verdict = await _read_scan(session, scan_id)
    ### The database did not answer: give no status and no verdict.
    except SQLAlchemyError:
        logger.exception("scan %s was not read", scan_id)
        raise _unavailable() from None
    ### No scan has this id: 404.
    if scan_status is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found.")
    ### Nothing will end this scan: its end could not be saved.
    if scan_status == "queued" and not running:
        scan_status = "failed"
    return ScanState(scan_id=scan_id, status=scan_status, verdict=verdict)


#### Tells the browser extension that the backend works.
#### Needs nothing.
#### Returns {"status": "ok"}.
@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


#### Reads the status of a scan and the verdict of a final one.
#### Needs session: open session; scan_id: id of the scan.
#### The status is read first: a scan seen as "final" was committed together with its verdict.
#### Returns the status, None for an unknown id, and the verdict, None unless the scan is final.
async def _read_scan(
    session: AsyncSession, scan_id: uuid.UUID
) -> tuple[ScanStatus | None, Verdict | None]:
    ## Stored status of the scan.
    scan_status = await read_scan_status(session, scan_id)
    ### The scan has a verdict: read it too.
    if scan_status == "final":
        return scan_status, await load_verdict(session, scan_id)
    ### The scan is unknown, waiting or failed: there is no verdict.
    else:
        return scan_status, None


#### Builds the answer for a request that failed because the database does not work.
#### Needs nothing.
#### Returns the HTTPException 503 with a message free of technical details.
def _unavailable() -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE)


#### Checks the requested address and builds the scan input from it.
#### Needs scan_request: body with the address and origin; api_settings: length limit and
#### research layers; scan_settings: scan time budget.
#### Rejects, in order, an address longer than the limit, one with characters the database
#### cannot store, one parse_url cannot decompose (including a scheme other than http/https) and
#### a local address; disables the research layers for origin "collector".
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
    ### The address has characters PostgreSQL does not accept: reject before parsing it.
    if not _is_storable(scan_request.url):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_ADDRESS_MESSAGE)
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
            status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_ADDRESS_MESSAGE
        ) from None
    ### The address points to the user's machine or local network: never scanned.
    if is_local_target(layer_input.target):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Local addresses (this computer or the local network) are not checked.",
        )
    return layer_input


#### Tells whether PostgreSQL can store a text.
#### Needs text: any text, also one read from JSON escapes.
#### PostgreSQL refuses the character U+0000, and an unpaired surrogate (U+D800-U+DFFF) has no
#### UTF-8 form.
#### Returns True when the text has neither.
def _is_storable(text: str) -> bool:
    return not any(char == "\x00" or "\ud800" <= char <= "\udfff" for char in text)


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


#### Runs a scan to its end, saves it and wakes up the waiting clients.
#### Needs layer_input: input of a scan already saved and registered as running; state: state of
#### the application with the layers, judge, session factory and running scans.
#### The scan leaves the running ones only after its end is committed, or after saving failed.
#### Returns nothing; the result is in the database.
async def _run_and_save(layer_input: LayerInput, state: State) -> None:
    ### Run the scan and save its end.
    try:
        ## What the scan produced, or None after an unexpected error.
        outcome = await _run_or_none(layer_input, state)
        await _save_end(state.sessions, layer_input.scan_id, outcome)
    ### The scan ended in any way, also by cancellation at shutdown: let nobody wait longer.
    finally:
        state.running_scans.finish(layer_input.scan_id)


#### Runs the orchestrator with the layers and judge of the application.
#### Needs layer_input: input of the scan; state: state of the application.
#### An unexpected exception is logged with the scan id. Cancellation at shutdown passes through.
#### Returns the ScanOutcome, or None when the orchestrator or the judge failed.
async def _run_or_none(layer_input: LayerInput, state: State) -> ScanOutcome | None:
    ### Run the scan.
    try:
        return await run_scan(layer_input, state.layers, state.judge)
    ### The orchestrator or the judge failed: the scan ends without results.
    except Exception:
        logger.exception("scan %s failed", layer_input.scan_id)
        return None


#### Saves the end of a scan: results, verdict and status together or not at all.
#### Needs sessions: session factory; scan_id: id of the scan; outcome: what the scan produced,
#### or None when it failed without results.
#### A scan with a verdict becomes "final", any other "failed". When the transaction fails, the
#### error is logged and the scan is marked as failed in a new one.
#### Returns nothing.
async def _save_end(
    sessions: async_sessionmaker[AsyncSession], scan_id: uuid.UUID, outcome: ScanOutcome | None
) -> None:
    ## Status the scan ends with.
    end: ScanStatus = "final" if outcome is not None and outcome.verdict is not None else "failed"
    ### Save everything in one transaction.
    try:
        async with sessions.begin() as session:
            ### The scan has results: save them with the verdict, if any.
            if outcome is not None:
                await save_outcome(session, outcome)
            await finish_scan(session, scan_id, end, utc_now())
    ### Nothing was saved: try to record at least that the scan ended.
    except Exception:
        logger.exception("results of scan %s were not saved", scan_id)
        await _mark_failed(sessions, scan_id)


#### Marks a scan as failed in a new transaction, after saving its end went wrong.
#### Needs sessions: session factory; scan_id: id of the scan.
#### Tries once; another error is only logged, and the next start of the API ends the scan.
#### Returns nothing.
async def _mark_failed(sessions: async_sessionmaker[AsyncSession], scan_id: uuid.UUID) -> None:
    ### Change the status.
    try:
        async with sessions.begin() as session:
            await finish_scan(session, scan_id, "failed", utc_now())
    ### The database still does not work: leave the scan queued.
    except Exception:
        logger.exception("scan %s was not marked as failed", scan_id)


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
