import pytest
from sqlalchemy import make_url
from strata_def_core.db import load_database_url

## Password with characters that have a meaning in an address.
PASSWORD = "p@ss:w/rd?#%41 [x]&é"

## Names of the variables that have no default.
REQUIRED = ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD")


#### Sets valid connection variables for every test of this file.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets the required variables and removes DB_PORT.
#### Returns nothing.
@pytest.fixture(autouse=True)
def database_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_HOST", "db.internal")
    monkeypatch.setenv("DB_NAME", "strata")
    monkeypatch.setenv("DB_USER", "strata_user")
    monkeypatch.setenv("DB_PASSWORD", PASSWORD)
    monkeypatch.delenv("DB_PORT", raising=False)


#### Checks that every part of the address comes from its variable.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets a port that differs from the default and reads all parts.
#### Returns nothing.
def test_url_is_built_from_variables(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_PORT", "6543")

    ## Address built from the environment.
    url = load_database_url()

    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database) == ("db.internal", 6543, "strata")
    assert url.username == "strata_user"


#### Checks that a missing or empty port means 5432.
#### Needs monkeypatch: pytest's environment patcher; value: text of DB_PORT, None for a missing
#### variable.
#### Returns nothing.
@pytest.mark.parametrize("value", [None, "", "  "])
def test_port_defaults_to_5432(monkeypatch: pytest.MonkeyPatch, value: str | None):
    ### A text is given: set the variable; otherwise it stays missing.
    if value is not None:
        monkeypatch.setenv("DB_PORT", value)

    assert load_database_url().port == 5432


#### Checks that a missing required variable is reported by name.
#### Needs monkeypatch: pytest's environment patcher; name: the variable.
#### Also checks that the message does not contain the password.
#### Returns nothing.
@pytest.mark.parametrize("name", REQUIRED)
def test_missing_variable_is_reported(monkeypatch: pytest.MonkeyPatch, name: str):
    monkeypatch.delenv(name)

    with pytest.raises(ValueError, match=f"^{name} must be set$") as error:
        load_database_url()

    assert PASSWORD not in str(error.value)


#### Checks that an empty required variable is reported like a missing one.
#### Needs monkeypatch: pytest's environment patcher; name: the variable; value: empty text.
#### Returns nothing.
@pytest.mark.parametrize("name", REQUIRED)
@pytest.mark.parametrize("value", ["", "  "])
def test_empty_variable_is_reported(monkeypatch: pytest.MonkeyPatch, name: str, value: str):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=f"^{name} must be set$"):
        load_database_url()


#### Checks that a wrong port is reported without the password.
#### Needs monkeypatch: pytest's environment patcher; value: text that is not a port.
#### Returns nothing.
@pytest.mark.parametrize("value", ["abc", "0", "65536", "-1", "54.32", "²"])
def test_wrong_port_is_reported(monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("DB_PORT", value)

    with pytest.raises(ValueError, match=r"^DB_PORT must be a port number") as error:
        load_database_url()

    assert PASSWORD not in str(error.value)


#### Checks that special characters of the password reach the driver unchanged.
#### Needs no parameters.
#### Reads the password directly and after writing the address out and parsing it again.
#### Returns nothing.
def test_password_with_special_characters_is_kept():
    ## Address built from the environment.
    url = load_database_url()

    assert url.password == PASSWORD
    assert make_url(url.render_as_string(hide_password=False)).password == PASSWORD


#### Checks that the text forms of the address hide the password.
#### Needs no parameters.
#### Looks for the password, also in its escaped form, in repr and str.
#### Returns nothing.
def test_password_is_hidden_in_text_forms():
    ## Address built from the environment.
    url = load_database_url()

    ### Check both text forms.
    for shown in (repr(url), str(url)):
        assert "***" in shown
        assert PASSWORD not in shown
        assert "p%40ss" not in shown
