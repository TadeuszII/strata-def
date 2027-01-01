import importlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL
from strata_def_contracts import Status, Verdict, VerdictValue

pytestmark = pytest.mark.db


#### Checks the full flow through the default application with the real url_lexical and
#### url_brand layers: a plain address is accepted, scanned in the background and allowed.
#### Needs database_url: database of the test; monkeypatch: pytest's environment patcher.
#### Sets the DB_* variables before importing the default application, which reads them during the
#### import; other settings come from the environment.
#### Returns nothing.
def test_api_flow_allows_plain_address(database_url: URL, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_HOST", database_url.host or "")
    monkeypatch.setenv("DB_PORT", str(database_url.port or ""))
    monkeypatch.setenv("DB_NAME", database_url.database or "")
    monkeypatch.setenv("DB_USER", database_url.username or "")
    monkeypatch.setenv("DB_PASSWORD", str(database_url.password or ""))
    ## Default application, connected to the database of the test.
    app = importlib.import_module("strata_def_api.app").app

    ### Run the application for the duration of the test.
    with TestClient(app) as client:
        ## Answer of POST /scan.
        accepted = client.post("/scan", json={"url": "https://example.com/"})
        assert accepted.status_code == 202
        ## Id of the started scan.
        scan_id = accepted.json()["scan_id"]

        ## Answer of GET /scan/{id}?wait=true.
        response = client.get(f"/scan/{scan_id}", params={"wait": "true"})

    assert response.status_code == 200
    ## Parsed answer.
    body = response.json()
    assert body["status"] == "final"
    ## Verdict validated against the contract.
    verdict = Verdict.model_validate(body["verdict"])
    assert verdict.verdict is VerdictValue.ALLOW
    assert {(s.layer_id, s.state) for s in verdict.layers} == {
        ("url_lexical", Status.OK),
        ("url_brand", Status.OK),
    }
