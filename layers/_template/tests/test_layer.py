import asyncio
from datetime import UTC, datetime, timedelta

from layer_template.layer import MANIFEST, assess, run
from strata_def_contracts import Effect, LayerInput, Mode, Origin, Role, Status, Target

## Real UUID version 7 used as the id of the scan in tests.
SCAN_ID = "019a5e2b-6c00-7a3e-8f21-4b5c6d7e8f90"


#### Builds a decomposed target for a host.
#### Needs host: ASCII host of the address; is_ip: whether the host is an IP address.
#### Fills the fields the way parse_url does for "https://<host>/login"; an IP address has no
#### registrable domain and no suffix.
#### Returns the Target.
def _target(host: str, is_ip: bool) -> Target:
    return Target(
        url=f"https://{host}/login",
        url_redacted=f"https://{host}/login",
        scheme="https",
        has_userinfo=False,
        userinfo="",
        has_backslash=False,
        host_unicode=host,
        host_ascii=host,
        subdomain="",
        registrable_domain="" if is_ip else host,
        suffix="" if is_ip else host.rsplit(".", 1)[-1],
        port=None,
        path="/login",
        is_ip=is_ip,
        ip_obfuscated=False,
        is_idn=False,
        on_platform=False,
    )


#### Builds the input of a live top-level scan created now with a 50-second deadline.
#### Needs target: the decomposed address to scan.
#### Uses the current UTC time so that run, which reads the real clock, starts before the
#### deadline.
#### Returns the LayerInput.
def _layer_input(target: Target) -> LayerInput:
    ## Moment the scan was created.
    created_at = datetime.now(UTC)
    return LayerInput(
        scan_id=SCAN_ID,
        mode=Mode.LIVE,
        origin=Origin.MANUAL,
        created_at=created_at,
        deadline_at=created_at + timedelta(seconds=50),
        target=target,
    )


#### Checks that the manifest is read from layer.yaml.
#### Needs no parameters.
#### Compares the identity fields of MANIFEST.
#### Returns nothing.
def test_manifest_loads():
    assert MANIFEST.id == "layer_template"
    assert MANIFEST.role is Role.ASSESSOR
    assert MANIFEST.version == "0.1.0"
    assert MANIFEST.reason_codes == ["layer_template.example"]


#### Checks that an address with an IP host scores 50 with the example reason.
#### Needs no parameters.
#### Runs assess on an IP target.
#### Returns nothing.
def test_assess_scores_ip_host():
    ## Outcome for the IP target.
    outcome = asyncio.run(assess(_layer_input(_target("192.0.2.1", is_ip=True))))

    assert outcome.score == 50.0
    assert len(outcome.reasons) == 1
    assert outcome.reasons[0].code == "layer_template.example"
    assert outcome.reasons[0].effect is Effect.RAISES
    assert outcome.reasons[0].params == {"host": "192.0.2.1"}
    assert outcome.features == {"is_ip": True}


#### Checks that an address with a domain host scores 0 without reasons.
#### Needs no parameters.
#### Runs assess on a domain target.
#### Returns nothing.
def test_assess_scores_domain_host():
    ## Outcome for the domain target.
    outcome = asyncio.run(assess(_layer_input(_target("example.com", is_ip=False))))

    assert outcome.score == 0.0
    assert outcome.reasons == []
    assert outcome.features == {"is_ip": False}


#### Checks that run returns a valid ok result of this layer.
#### Needs no parameters.
#### Runs the layer entry point on an IP target.
#### Returns nothing.
def test_run_returns_ok_result():
    ## Result of the layer.
    result = asyncio.run(run(_layer_input(_target("192.0.2.1", is_ip=True))))

    assert result is not None
    assert result.status is Status.OK
    assert result.layer_id == "layer_template"
    assert result.layer_version == MANIFEST.version
    assert result.score == 50.0
