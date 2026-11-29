import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from strata_def_aggregator.orchestrator import Judge, LayerEntry
from strata_def_core.settings import ScanSettings

from strata_def_api.routes import router
from strata_def_api.settings import ApiSettings
from strata_def_api.store import ScanStore


#### Builds the HTTP API application with the given layers, judge and settings.
#### Needs layers: the layers every scan runs, in result order; judge: function deciding the
#### verdict; scan_settings: scan time budget; api_settings: settings of the API.
#### Puts the parts, an empty scan store and an empty set of running tasks into app.state and
#### attaches the endpoints; running scans are cancelled when the application stops.
#### Returns the FastAPI application.
def create_app(
    layers: list[LayerEntry],
    judge: Judge,
    scan_settings: ScanSettings,
    api_settings: ApiSettings,
) -> FastAPI:
    ## The application.
    app = FastAPI(title="Strata defensionis API", lifespan=_lifespan)
    app.state.layers = layers
    app.state.judge = judge
    app.state.scan_settings = scan_settings
    app.state.api_settings = api_settings
    app.state.store = ScanStore()
    app.state.scan_tasks = set()
    app.include_router(router)
    return app


#### Runs the application and cleans up when it stops.
#### Needs app: the application with state.scan_tasks.
#### Yields while the application serves requests; afterwards cancels the scans still
#### running and waits until they stop, so no task outlives the event loop.
#### Yields nothing.
@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    ## Scans still running at shutdown.
    tasks = list(app.state.scan_tasks)
    ### Request cancellation of each running scan.
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
