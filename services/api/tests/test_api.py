import uuid

import pytest
from strata_def_api.settings import ApiSettings
from strata_def_contracts import LayerInput, Origin, Status, Verdict, VerdictValue
from strata_def_core.ids import new_uuid7
from strata_def_core.settings import ScanSettings

pytestmark = pytest.mark.db

## Ordinary public address scanned in the tests.
URL = "https://example.com/login"


#### Starts a scan and returns its id.
#### Needs client: test client of the application; url: address to scan; origin: origin
#### sent in the body, left out when None.
#### Posts the body, checks the 202 status and reads the id.
#### Returns the scan id as text.
def _start(client, url: str = URL, origin: str | None = None) -> str:
    ## Body of the request.
    body = {"url": url} if origin is None else {"url": url, "origin": origin}
    ## Answer of POST /scan.
    response = client.post("/scan", json=body)
    assert response.status_code == 202, response.text
    return response.json()["scan_id"]


#### Checks that a valid address is accepted at once with a UUID version 7 scan id.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_returns_202_with_uuid7(fake_layer, make_client):
    ## Client of an application with one fast layer.
    client = make_client([fake_layer()])

    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": URL})

    assert response.status_code == 202
    assert uuid.UUID(response.json()["scan_id"]).version == 7


#### Checks that waiting gives the final verdict with the fake layer's result in it.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_get_scan_wait_returns_final_verdict(fake_layer, make_client):
    ## Client of an application with one layer scoring 10.
    client = make_client([fake_layer("fake", score=10.0)])
    ## Id of the started scan.
    scan_id = _start(client)

    ## Answer of GET /scan/{id}?wait=true.
    response = client.get(f"/scan/{scan_id}", params={"wait": "true"})

    assert response.status_code == 200
    ## Parsed answer.
    body = response.json()
    assert body["scan_id"] == scan_id
    assert body["status"] == "final"
    ## Verdict validated against the contract.
    verdict = Verdict.model_validate(body["verdict"])
    assert str(verdict.scan_id) == scan_id
    assert verdict.verdict is VerdictValue.ALLOW
    assert verdict.risk == 10.0
    assert [(s.layer_id, s.state, s.score) for s in verdict.layers] == [("fake", Status.OK, 10.0)]


#### Checks that reading a scan right after starting it, without waiting, gives "queued".
#### Needs fake_layer and make_client fixtures.
#### The layer works far longer than the test; it is cancelled when the client closes.
#### Returns nothing.
def test_get_scan_without_wait_returns_queued_for_slow_layer(fake_layer, make_client):
    ## Client of an application with one slow layer.
    client = make_client([fake_layer(delay=30.0)])
    ## Id of the started scan.
    scan_id = _start(client)

    ## Answer of GET /scan/{id}.
    response = client.get(f"/scan/{scan_id}")

    assert response.status_code == 200
    assert response.json() == {"scan_id": scan_id, "status": "queued", "verdict": None}


#### Checks that waiting gives up after scan_timeout_s and returns "queued" when the scan
#### still has not ended.
#### Needs fake_layer and make_client fixtures.
#### The layer outlives the 0.1 s layer deadline and keeps working 2 s after it is
#### cancelled, so the scan ends long after the 0.2 s wait limit.
#### Returns nothing.
def test_get_scan_wait_returns_queued_after_timeout(fake_layer, make_client):
    ## Client with a 0.2 s scan budget and a layer slow to stop.
    client = make_client(
        [fake_layer(delay=30.0, linger_s=2.0)],
        scan_settings=ScanSettings(scan_timeout_s=0.2, layer_deadline_s=0.1, judge_reserve_s=0.1),
    )
    ## Id of the started scan.
    scan_id = _start(client)

    ## Answer of GET /scan/{id}?wait=true.
    response = client.get(f"/scan/{scan_id}", params={"wait": "true"})

    assert response.json()["status"] == "queued"


#### Checks that a scan where no layer gave a score ends as "failed" without a verdict.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_get_scan_all_layers_without_score_returns_failed(fake_layer, make_client):
    ## Client of an application whose two layers both fail.
    client = make_client(
        [fake_layer("first", error=RuntimeError("boom")), fake_layer("second", error=OSError())]
    )
    ## Id of the started scan.
    scan_id = _start(client)

    ## Answer of GET /scan/{id}?wait=true.
    response = client.get(f"/scan/{scan_id}", params={"wait": "true"})

    assert response.json() == {"scan_id": scan_id, "status": "failed", "verdict": None}


#### Checks that a scan whose judge raises ends as "failed" instead of staying queued.
#### Needs fake_layer and make_client fixtures.
#### Replaces the judge in app.state with one that raises.
#### Returns nothing.
def test_get_scan_judge_error_returns_failed(fake_layer, make_client):
    ## Client of an application with one fast layer.
    client = make_client([fake_layer()])

    #### Judge that always fails.
    #### Needs results and clock (unused).
    #### Raises RuntimeError.
    def broken_judge(results, clock):
        raise RuntimeError("judge broken")

    client.app.state.judge = broken_judge
    ## Id of the started scan.
    scan_id = _start(client)

    ## Answer of GET /scan/{id}?wait=true.
    response = client.get(f"/scan/{scan_id}", params={"wait": "true"})

    assert response.json()["status"] == "failed"


#### Checks that an address longer than the limit is rejected with a readable message.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_rejects_too_long_address(fake_layer, make_client):
    ## Client with a 2048-character limit.
    client = make_client([fake_layer()])
    ## Address of 2049 characters.
    url = "https://example.com/" + "a" * (2049 - len("https://example.com/"))

    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": url})

    assert response.status_code == 422
    assert response.json() == {"detail": "The address is too long (at most 2048 characters)."}


#### Checks that an address exactly at the limit is accepted.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_accepts_address_at_length_limit(fake_layer, make_client):
    ## Client with a 40-character limit.
    client = make_client([fake_layer()], api_settings=ApiSettings(max_url_length=40))
    ## Address of exactly 40 characters.
    url = "https://example.com/" + "a" * 20

    assert len(url) == 40
    _start(client, url)


#### Checks that an address with another scheme or one parse_url cannot decompose is
#### rejected with a message free of technical details.
#### Needs url: rejected address (parametrized); fake_layer and make_client fixtures.
#### Returns nothing.
@pytest.mark.parametrize(
    "url", ["ftp://example.com/file", "https://", "not a url", "http://a b.com/", ""]
)
def test_post_scan_rejects_invalid_address(url: str, fake_layer, make_client):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": url})

    assert response.status_code == 422
    assert response.json() == {"detail": "The address is not a valid http or https address."}


#### Checks that local addresses are never scanned.
#### Needs url: local address (parametrized); fake_layer and make_client fixtures.
#### Returns nothing.
@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8080/",
        "http://127.0.0.1/",
        "http://192.168.1.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://printer.local/",
        "http://intranet/",
    ],
)
def test_post_scan_rejects_local_address(url: str, fake_layer, make_client):
    ## Calls received by the layer; must stay empty.
    calls: list[LayerInput] = []
    ## Client of an application with one recording layer.
    client = make_client([fake_layer(calls=calls)])

    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": url})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Local addresses (this computer or the local network) are not checked."
    }
    assert calls == []


#### Checks that the internal origin "replay" is refused.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_rejects_replay_origin(fake_layer, make_client):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of POST /scan.
    response = client.post("/scan", json={"url": URL, "origin": "replay"})

    assert response.status_code == 422


#### Checks that a body without origin is scanned with origin "api".
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_default_origin_is_api(fake_layer, make_client):
    ## Inputs received by the layer.
    calls: list[LayerInput] = []
    ## Client of an application with one recording layer.
    client = make_client([fake_layer(calls=calls)])

    client.get(f"/scan/{_start(client)}", params={"wait": "true"})

    assert [c.origin for c in calls] == [Origin.API]


#### Checks which layers a scan disables by its origin: the research layers only for
#### "collector".
#### Needs origin: origin of the request; expected: disabled layers the layer must see
#### (parametrized); fake_layer and make_client fixtures.
#### Returns nothing.
@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("collector", ["url_blocklist"]),
        ("extension_click", []),
        ("interstitial", []),
        ("manual", []),
        ("api", []),
    ],
)
def test_post_scan_research_disabled_layers(
    origin: str, expected: list[str], fake_layer, make_client
):
    ## Inputs received by the layer.
    calls: list[LayerInput] = []
    ## Client of an application with one recording layer and default settings.
    client = make_client([fake_layer(calls=calls)])

    client.get(f"/scan/{_start(client, origin=origin)}", params={"wait": "true"})

    assert [c.disabled_layers for c in calls] == [expected]


#### Checks that with an empty research setting a collector scan disables nothing.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_collector_with_empty_research_setting(fake_layer, make_client):
    ## Inputs received by the layer.
    calls: list[LayerInput] = []
    ## Client with no research layers.
    client = make_client(
        [fake_layer(calls=calls)], api_settings=ApiSettings(research_disabled_layers=())
    )

    client.get(f"/scan/{_start(client, origin='collector')}", params={"wait": "true"})

    assert [c.disabled_layers for c in calls] == [[]]


#### Checks that a research layer present in the application is skipped as disabled in a
#### collector scan and does not count as missing.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_post_scan_collector_skips_research_layer(fake_layer, make_client):
    ## Client with a fake url_blocklist layer next to an ordinary one.
    client = make_client([fake_layer("fake", score=10.0), fake_layer("url_blocklist", score=90.0)])

    ## Answer of GET /scan/{id}?wait=true.
    body = client.get(f"/scan/{_start(client, origin='collector')}", params={"wait": "true"}).json()

    ## Verdict validated against the contract.
    verdict = Verdict.model_validate(body["verdict"])
    assert verdict.risk == 10.0
    assert [(s.layer_id, s.state, s.skip_reason) for s in verdict.layers][1] == (
        "url_blocklist",
        Status.SKIPPED,
        "disabled",
    )
    assert verdict.missing_layers == []


#### Checks that an unknown scan id gives 404.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_get_scan_unknown_id_returns_404(fake_layer, make_client):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of GET /scan/{id} for an id never issued.
    response = client.get(f"/scan/{new_uuid7()}")

    assert response.status_code == 404


#### Checks that a scan id that is not a UUID gives 422.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_get_scan_non_uuid_id_returns_422(fake_layer, make_client):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    assert client.get("/scan/not-a-uuid").status_code == 422


#### Checks that the health endpoint answers ok.
#### Needs fake_layer and make_client fixtures.
#### Returns nothing.
def test_health_returns_ok(fake_layer, make_client):
    ## Client of an application with one layer.
    client = make_client([fake_layer()])

    ## Answer of GET /health.
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
