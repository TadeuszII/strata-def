import pytest
from strata_def_api.settings import ApiSettings, load_api_settings

## Environment variables read by load_api_settings.
SETTING_VARIABLES = ("API_MAX_URL_LENGTH", "RESEARCH_DISABLED_LAYERS", "API_HOST", "API_PORT")


#### Removes the API variables from the environment before every test.
#### Needs monkeypatch: pytest's environment patcher.
#### Deletes each variable if set, so the defaults apply unless a test sets them.
#### Returns nothing.
@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch):
    ### Go through the variables one by one.
    for name in SETTING_VARIABLES:
        monkeypatch.delenv(name, raising=False)


#### Checks the defaults: 2048 characters, url_blocklist, 127.0.0.1:8000.
#### Needs no parameters.
#### Returns nothing.
def test_load_api_settings_uses_defaults():
    assert load_api_settings() == ApiSettings(
        max_url_length=2048,
        research_disabled_layers=("url_blocklist",),
        host="127.0.0.1",
        port=8000,
    )


#### Checks that the variables set in the environment are read, with spaces around layer
#### ids removed.
#### Needs monkeypatch: pytest's environment patcher.
#### Returns nothing.
def test_load_api_settings_reads_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("API_MAX_URL_LENGTH", "100")
    monkeypatch.setenv("RESEARCH_DISABLED_LAYERS", " url_blocklist , url_ml ,")
    monkeypatch.setenv("API_HOST", "0.0.0.0")
    monkeypatch.setenv("API_PORT", "9000")

    assert load_api_settings() == ApiSettings(
        max_url_length=100,
        research_disabled_layers=("url_blocklist", "url_ml"),
        host="0.0.0.0",
        port=9000,
    )


#### Checks that an empty research setting means no layer is disabled.
#### Needs monkeypatch: pytest's environment patcher.
#### Returns nothing.
def test_load_api_settings_empty_research_layers(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RESEARCH_DISABLED_LAYERS", "")

    assert load_api_settings().research_disabled_layers == ()


#### Checks that a number variable with text that is not a whole number is rejected.
#### Needs name: the variable (parametrized); monkeypatch: pytest's environment patcher.
#### Returns nothing.
@pytest.mark.parametrize("name", ["API_MAX_URL_LENGTH", "API_PORT"])
def test_load_api_settings_rejects_non_integer(name: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(name, "12.5")

    with pytest.raises(ValueError, match=name):
        load_api_settings()


#### Checks that values out of range are rejected when the settings are created.
#### Needs fields: settings to create (parametrized); match: expected text of the error.
#### Returns nothing.
@pytest.mark.parametrize(
    ("fields", "match"),
    [
        ({"max_url_length": 0}, "API_MAX_URL_LENGTH"),
        ({"port": 0}, "API_PORT"),
        ({"port": 65536}, "API_PORT"),
        ({"research_disabled_layers": ("URL-Blocklist",)}, "RESEARCH_DISABLED_LAYERS"),
    ],
)
def test_api_settings_rejects_invalid_values(fields: dict, match: str):
    with pytest.raises(ValueError, match=match):
        ApiSettings(**fields)
