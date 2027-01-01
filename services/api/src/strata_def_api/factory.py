import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from strata_def_aggregator.orchestrator import Judge, LayerEntry
from strata_def_core.layer_runtime import utc_now
from strata_def_core.settings import ScanSettings

from strata_def_api.persistence import fail_queued_scans
from strata_def_api.routes import router
from strata_def_api.settings import ApiSettings
from strata_def_api.store import RunningScans

## Longest time to open one connection to the database, in seconds.
DB_CONNECT_TIMEOUT_S = 5

## Logger of the start of the application.
logger = logging.getLogger(__name__)


#### Builds the HTTP API application with the given layers, judge, settings and database.
#### Needs layers: the layers every scan runs, in result order; judge: function deciding the
#### verdict; scan_settings: scan time budget; api_settings: settings of the API; database_url:
#### address of a database whose tables already exist.
#### Puts the parts, an empty set of running scans and an empty set of running tasks into
#### app.state and attaches the endpoints and the answer for malformed requests. The database is
#### contacted only when the application starts.
#### Returns the FastAPI application.
def create_app(
    layers: list[LayerEntry],
    judge: Judge,
    scan_settings: ScanSettings,
    api_settings: ApiSettings,
    database_url: URL,
) -> FastAPI:
    ## The application.
    app = FastAPI(title="Strata defensionis API", lifespan=_lifespan)
    app.state.layers = layers
    app.state.judge = judge
    app.state.scan_settings = scan_settings
    app.state.api_settings = api_settings
    app.state.database_url = database_url
    app.state.running_scans = RunningScans()
    app.state.scan_tasks = set()
    app.add_exception_handler(RequestValidationError, _malformed_request_answer)
    app.include_router(router)
    return app


#### Builds the answer for a request that does not match the form an endpoint expects.
#### Needs request: the HTTP request (unused); exc: the errors found in it.
#### Keeps only the type, place and message of each error. The sent value is left out: the answer
#### does not repeat data of the client, and an unpaired surrogate could not be encoded in it.
#### Returns the answer 422 with the list of errors in "detail".
async def _malformed_request_answer(request: Request, exc: RequestValidationError) -> JSONResponse:
    ## Errors without the sent values.
    errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse({"detail": errors}, status.HTTP_422_UNPROCESSABLE_CONTENT)


#### Connects the application to the database while it runs and cleans up when it stops.
#### Needs app: the application with state.database_url and state.scan_tasks.
#### Before serving requests puts the session factory into state.sessions and ends the scans
#### interrupted by the previous stop; an error there, such as no answer from the database or
#### missing tables, stops the start. Afterwards cancels the running scans and only then closes
#### the connections they use.
#### Yields nothing.
@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    ## Engine of this run of the application; it belongs to the current event loop.
    engine = _create_engine(app.state.database_url)
    ### Serve requests.
    try:
        # Objects stay readable after a commit, because a reload would need await.
        app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        await _fail_interrupted_scans(app.state.sessions)
        yield
        await _cancel_scans(app.state.scan_tasks)
    ### The application stops or did not start: close all connections.
    finally:
        await engine.dispose()


#### Creates the database engine of the API.
#### Needs database_url: address of the database.
#### Every connection is checked before use, so the API works again after a restart of the
#### database, and opening one takes at most DB_CONNECT_TIMEOUT_S. Values of SQL parameters are
#### left out of error messages, because they hold full addresses with their parameters.
#### Returns the AsyncEngine; it opens no connection yet.
def _create_engine(database_url: URL) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": DB_CONNECT_TIMEOUT_S},
    )


#### Ends the scans that the previous stop of the API interrupted.
#### Needs sessions: session factory of the application.
#### Marks every "queued" scan as "failed" in one transaction and logs their number. This is
#### correct only because exactly one API task with one process runs: at its start no scan can
#### be running anywhere, so a queued one will never end by itself.
#### Returns nothing.
async def _fail_interrupted_scans(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions.begin() as session:
        ## Number of interrupted scans.
        count = await fail_queued_scans(session, utc_now())
    logger.info("Interrupted scans marked as failed: %d", count)


#### Cancels the scans still running at shutdown.
#### Needs tasks: running tasks of the application.
#### Waits until they stop, so no task outlives the event loop. Their rows stay "queued" and the
#### next start marks them as failed.
#### Returns nothing.
async def _cancel_scans(tasks: set[asyncio.Task[None]]) -> None:
    ## Tasks at this moment; each one leaves the original set when it stops.
    running = list(tasks)
    ### Request cancellation of each running scan.
    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
