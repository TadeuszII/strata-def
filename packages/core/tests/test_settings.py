import pytest
from strata_def_core.settings import ScanSettings, load_scan_settings

## Environment variables read by load_scan_settings.
SETTING_VARIABLES = ("SCAN_TIMEOUT_S", "LAYER_DEADLINE_S", "JUDGE_RESERVE_S")


#### Removes the scan time variables from the environment before every test.
#### Needs monkeypatch: pytest's environment patcher.
#### Deletes each variable if set, so the defaults apply unless a test sets them.
#### Returns nothing.
@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch):
    ### Go through the variables one by one.
    for name in SETTING_VARIABLES:
        monkeypatch.delenv(name, raising=False)


#### Checks that without variables the plan defaults 60, 50 and 10 seconds apply.
#### Needs no parameters.
#### Loads the settings from a clean environment.
#### Returns nothing.
def test_load_scan_settings_uses_defaults():
    assert load_scan_settings() == ScanSettings(
        scan_timeout_s=60.0, layer_deadline_s=50.0, judge_reserve_s=10.0
    )


#### Checks that the variables set in the environment are read.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets a consistent budget of 30 = 25 + 5 seconds and loads it.
#### Returns nothing.
def test_load_scan_settings_reads_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCAN_TIMEOUT_S", "30")
    monkeypatch.setenv("LAYER_DEADLINE_S", "25")
    monkeypatch.setenv("JUDGE_RESERVE_S", "5")

    assert load_scan_settings() == ScanSettings(
        scan_timeout_s=30.0, layer_deadline_s=25.0, judge_reserve_s=5.0
    )


#### Checks that fractional seconds are accepted when the parts add up.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets 0.3 = 0.1 + 0.2, which is not exact in floating point.
#### Returns nothing.
def test_load_scan_settings_accepts_fractional_seconds(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCAN_TIMEOUT_S", "0.3")
    monkeypatch.setenv("LAYER_DEADLINE_S", "0.1")
    monkeypatch.setenv("JUDGE_RESERVE_S", "0.2")

    assert load_scan_settings().layer_deadline_s == 0.1


#### Checks that an empty variable takes its default.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets SCAN_TIMEOUT_S to an empty text.
#### Returns nothing.
def test_load_scan_settings_treats_empty_as_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCAN_TIMEOUT_S", "")

    assert load_scan_settings().scan_timeout_s == 60.0


#### Checks that a budget whose parts do not add up gives a readable error.
#### Needs monkeypatch: pytest's environment patcher.
#### Changes only LAYER_DEADLINE_S, so 40 + 10 != 60.
#### Returns nothing.
def test_load_scan_settings_rejects_parts_not_adding_up(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LAYER_DEADLINE_S", "40")

    ### The sum rule is broken: expect an error naming the variables.
    with pytest.raises(ValueError, match="LAYER_DEADLINE_S \\+ JUDGE_RESERVE_S must equal"):
        load_scan_settings()


#### Checks that a zero or negative value gives a readable error.
#### Needs monkeypatch: pytest's environment patcher; values: the three settings in the order
#### of SETTING_VARIABLES, adding up but with one not positive; name: the variable to blame.
#### Sets the variables and loads the settings.
#### Returns nothing.
@pytest.mark.parametrize(
    ("values", "name"),
    [
        (("60", "60", "0"), "JUDGE_RESERVE_S"),
        (("60", "70", "-10"), "JUDGE_RESERVE_S"),
        (("10", "0", "10"), "LAYER_DEADLINE_S"),
        (("0", "-10", "10"), "SCAN_TIMEOUT_S"),
    ],
)
def test_load_scan_settings_rejects_non_positive(
    monkeypatch: pytest.MonkeyPatch, values: tuple[str, str, str], name: str
):
    ### Set each variable to its test value.
    for variable, value in zip(SETTING_VARIABLES, values, strict=True):
        monkeypatch.setenv(variable, value)

    ### A value is not positive: expect an error naming it.
    with pytest.raises(ValueError, match=f"{name} must be greater than 0"):
        load_scan_settings()


#### Checks that a value that is not a number gives a readable error.
#### Needs monkeypatch: pytest's environment patcher.
#### Sets SCAN_TIMEOUT_S to a text with a unit.
#### Returns nothing.
def test_load_scan_settings_rejects_non_number(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SCAN_TIMEOUT_S", "60s")

    ### The value is not a number: expect an error naming the variable.
    with pytest.raises(ValueError, match="SCAN_TIMEOUT_S must be a number of seconds"):
        load_scan_settings()


#### Checks that settings created directly are checked as well.
#### Needs no parameters.
#### Creates ScanSettings with parts that do not add up.
#### Returns nothing.
def test_scan_settings_checks_rules_on_creation():
    ### The sum rule is broken: expect an error.
    with pytest.raises(ValueError, match="must equal"):
        ScanSettings(scan_timeout_s=60.0, layer_deadline_s=55.0, judge_reserve_s=10.0)
