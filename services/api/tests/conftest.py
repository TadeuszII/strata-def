import asyncio
from collections.abc import Callable, Iterator
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, NullPool, create_engine
from strata_def_aggregator.judges.weights import WeightsJudge
from strata_def_aggregator.orchestrator import Judge, LayerEntry
from strata_def_api.factory import create_app
from strata_def_api.settings import ApiSettings
from strata_def_contracts import LayerInput, LayerManifest, LayerResult, Role
from strata_def_core.layer_runtime import LayerOutcome, run_layer
from strata_def_core.settings import ScanSettings

## Function building a fake layer; see the fake_layer fixture for its parameters.
type FakeLayerFactory = Callable[..., LayerEntry]

## Function building a test client of an application; see the make_client fixture.
type ClientFactory = Callable[..., TestClient]


#### Builds a manifest of a fake assessor layer.
#### Needs layer_id: id of the layer.
#### Returns the LayerManifest.
def _manifest(layer_id: str) -> LayerManifest:
    return LayerManifest(
        id=layer_id,
        name=f"Fake {layer_id}",
        latin="Stratum fictum",
        part="I",
        role=Role.ASSESSOR,
        version="0.0.1",
        needs=[],
        description="Fake layer used in API tests.",
        reason_codes=[],
    )


#### Provides a function that builds fake layers going through run_layer.
#### Needs no parameters.
#### Returns the function described below.
@pytest.fixture
def fake_layer() -> FakeLayerFactory:
    #### Builds one fake layer.
    #### Needs layer_id: id of the layer; score: score it returns; delay: seconds it works;
    #### error: exception it raises after the delay, or None; calls: list to which each
    #### received input is added, or None; linger_s: seconds the layer keeps working after
    #### it is cancelled, simulating a layer slow to stop; make_outcome: function called inside
    #### the layer to build its outcome, or None to return the score alone.
    #### Returns the LayerEntry.
    def make(
        layer_id: str = "fake",
        score: float = 10.0,
        delay: float = 0.0,
        error: Exception | None = None,
        calls: list[LayerInput] | None = None,
        linger_s: float = 0.0,
        make_outcome: Callable[[], LayerOutcome] | None = None,
    ) -> LayerEntry:
        ## Manifest of the fake layer.
        manifest = _manifest(layer_id)

        #### Waits, then returns the fixed score or the built outcome, or raises the given error.
        #### Needs layer_input: input of the scan.
        #### Records the input and sleeps for delay; on cancellation sleeps linger_s more
        #### before letting the cancellation through.
        #### Returns the LayerOutcome.
        async def assess(layer_input: LayerInput) -> LayerOutcome:
            ### A call list was given: record the input.
            if calls is not None:
                calls.append(layer_input)
            ### Work for the given time.
            try:
                await asyncio.sleep(delay)
            ### The layer was cancelled: keep working a while, then stop.
            except asyncio.CancelledError:
                await asyncio.sleep(linger_s)
                raise
            ### An error was given: fail the way a broken layer would.
            if error is not None:
                raise error
            ### The outcome is built by the test: return it.
            if make_outcome is not None:
                return make_outcome()
            return LayerOutcome(score=score)

        #### Runs the fake layer through the shared runtime.
        #### Needs layer_input: input of the scan.
        #### Returns the LayerResult, or None when the layer is disabled.
        async def run(layer_input: LayerInput) -> LayerResult | None:
            return await run_layer(manifest, assess, layer_input)

        return LayerEntry(manifest=manifest, run=run)

    return make


#### Provides a function that starts test clients of applications built by create_app.
#### Needs database_url: database of the test, used by every application unless it names another.
#### Each client is entered as a context manager, so the application's event loop keeps
#### running between requests (background scans continue) and its lifespan runs; every
#### client is closed after the test.
#### Yields the function described below.
@pytest.fixture
def make_client(database_url: URL) -> Iterator[ClientFactory]:
    ## Open clients, closed together after the test.
    with ExitStack() as stack:
        #### Starts a client of an application with the given layers.
        #### Needs layers: layers of the application; scan_settings: scan time budget,
        #### defaults by default; api_settings: API settings, defaults by default; judge: the
        #### judge, by default the weights judge with no weights file, so the risk is the mean
        #### score; url: address of the database, that of the test by default.
        #### Returns the started TestClient.
        def make(
            layers: list[LayerEntry],
            scan_settings: ScanSettings | None = None,
            api_settings: ApiSettings | None = None,
            judge: Judge | None = None,
            url: URL = database_url,
        ) -> TestClient:
            ## Application under test.
            app = create_app(
                layers=layers,
                judge=judge or WeightsJudge(),
                scan_settings=scan_settings or ScanSettings(),
                api_settings=api_settings or ApiSettings(),
                database_url=url,
            )
            return stack.enter_context(TestClient(app))

        yield make


#### Provides an engine for looking into the database of the test.
#### Needs database_url: database of the test.
#### Keeps no connections between uses, so none of them outlives the database.
#### Yields the Engine.
@pytest.fixture
def database(database_url: URL) -> Iterator[Engine]:
    ## Engine with its own connections, independent of the application.
    engine = create_engine(database_url, poolclass=NullPool)
    yield engine
    engine.dispose()
