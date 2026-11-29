from typing import Any

import pytest

## Real UUID version 7 used as the id of the scan in examples.
SCAN_ID = "019a5e2b-6c00-7a3e-8f21-4b5c6d7e8f90"

## Real UUID version 7 used as the id of a parent or replayed scan in examples.
OTHER_SCAN_ID = "019a5e2b-6c00-7b11-9a22-0c1d2e3f4a5b"


#### Provides a second real UUID version 7, different from the example scan id.
#### Needs no parameters.
#### Returns the OTHER_SCAN_ID text, for parent_scan_id and replay_of_scan_id in tests.
@pytest.fixture
def other_scan_id() -> str:
    return OTHER_SCAN_ID


#### Builds the decomposed form of https://paypa1.co.uk/login?session=abc.
#### Needs no parameters.
#### Writes the fields in the order and values produced by parse_url for this address.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def target_example() -> dict[str, Any]:
    return {
        "url": "https://paypa1.co.uk/login?session=abc",
        "url_redacted": "https://paypa1.co.uk/login",
        "scheme": "https",
        "has_userinfo": False,
        "userinfo": "",
        "has_backslash": False,
        "host_unicode": "paypa1.co.uk",
        "host_ascii": "paypa1.co.uk",
        "subdomain": "",
        "registrable_domain": "paypa1.co.uk",
        "suffix": "co.uk",
        "port": None,
        "path": "/login",
        "is_ip": False,
        "ip_obfuscated": False,
        "is_idn": False,
        "on_platform": False,
    }


#### Builds the layer input example from the task description.
#### Needs target_example: the decomposed target dict fixture.
#### Fills a live top-level scan with a 50-second deadline and no artifacts.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def layer_input_example(target_example: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "scan_id": SCAN_ID,
        "parent_scan_id": None,
        "depth": 0,
        "mode": "live",
        "origin": "extension_click",
        "replay_of_scan_id": None,
        "created_at": "2026-11-07T14:40:00.000Z",
        "deadline_at": "2026-11-07T14:40:50.000Z",
        "disabled_layers": [],
        "target": target_example,
        "artifacts": None,
    }


#### Builds a Scraper artifacts example for the same address.
#### Needs target_example: the decomposed target dict fixture, used as the final target.
#### Fills s3:// references and a one-hop redirect chain.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def artifacts_example(target_example: dict[str, Any]) -> dict[str, Any]:
    return {
        "snapshot_id": "snap-001",
        "final_url": "https://paypa1.co.uk/login?session=abc",
        "final_target": target_example,
        "http_status": 200,
        "raw_html": "s3://snapshots/snap-001/raw.html",
        "rendered_dom": "s3://snapshots/snap-001/dom.html",
        "screenshot": "s3://snapshots/snap-001/screen.png",
        "favicon": None,
        "navigation_chain": [{"url": "http://paypa1.co.uk/login", "type": "http_301"}],
        "load_interrupted": False,
        "fetched_at": "2026-11-07T14:40:03.000Z",
        "fetcher": "playwright-chromium/1.0",
    }


#### Builds the layer result example from the task description.
#### Needs no parameters.
#### Fills a successful url_brand result with one typosquat reason and flat features.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def layer_result_example() -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "scan_id": SCAN_ID,
        "layer_id": "url_brand",
        "layer_version": "2.0.0",
        "artifact_versions": {},
        "source": "layer",
        "status": "ok",
        "skip_reason": None,
        "score": 85.0,
        "reasons": [
            {
                "code": "url_brand.typosquat",
                "effect": "raises",
                "params": {"brand": "PayPal", "official": "paypal.com", "distance": 1},
                "text": "Domain is 1 edit away from paypal.com",
            }
        ],
        "features": {
            "best_similarity": 0.92,
            "matched_brand": "PayPal",
            "damerau_distance": 1,
            "homoglyph_match": False,
        },
        "final_url": None,
        "produced": None,
        "evidence": None,
        "error": None,
        "late": False,
        "partial": False,
        "started_at": "2026-11-07T14:40:00.010Z",
        "finished_at": "2026-11-07T14:40:00.022Z",
        "latency_ms": 12,
    }


#### Builds the verdict example from the task description.
#### Needs no parameters.
#### Fills a BLOCK verdict from layer results with one timed-out layer and navigation data.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def verdict_example() -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "scan_id": SCAN_ID,
        "source": "layers",
        "verdict": "BLOCK",
        "risk": 91.0,
        "judge": {"id": "meta_model", "version": "1.2.0", "input_mode": "T2"},
        "layers": [
            {
                "layer_id": "url_brand",
                "state": "ok",
                "score": 85.0,
                "score_calibrated": 88.0,
                "reasons": [],
            },
            {"layer_id": "content_dl", "state": "timeout"},
        ],
        "subscan": None,
        "navigation": {
            "final_url_redacted": "https://paypa1-verify.com/signin",
            "final_registrable_domain": "paypa1-verify.com",
            "final_on_platform": False,
            "final_is_shortener": False,
            "chain_redacted": [
                "https://paypa1.co.uk/login",
                "https://paypa1-verify.com/signin",
            ],
        },
        "missing_layers": ["content_dl"],
        "decided_at": "2026-11-07T14:40:51.200Z",
    }
