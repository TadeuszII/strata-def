import uvicorn

from strata_def_api.app import app


#### Starts the API server.
#### Needs the default application, whose api_settings hold the listening address and port
#### read from API_HOST and API_PORT.
#### Runs Uvicorn with the access log turned off, so client IP addresses never reach the logs.
#### Returns nothing; blocks until the server stops.
def main() -> None:
    ## Settings with the listening address and port.
    settings = app.state.api_settings
    uvicorn.run(app, host=settings.host, port=settings.port, access_log=False)


### Started as "python -m strata_def_api": run the server.
if __name__ == "__main__":
    main()
