from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from url_brand.layer import CONFIG, RULES_PATH
from url_brand.rules import load_config


#### Checks that the repository rules.yaml loads with its starting values.
#### Needs no parameters.
#### Returns nothing.
def test_repository_rules_load():
    assert CONFIG.points == {
        "homoglyph": 90,
        "typosquat_permutation": 80,
        "typosquat_similarity": 70,
        "in_userinfo": 80,
        "in_subdomain": 70,
        "in_domain": 60,
        "in_path": 30,
        "in_domain_short": 30,
        "in_subdomain_short": 30,
        "in_userinfo_short": 40,
        "in_path_short": 10,
    }
    assert CONFIG.min_name_length == 3
    assert CONFIG.short_name_max_length == 4
    assert CONFIG.similarity_min_length == 7
    assert CONFIG.similarity_threshold == 0.85
    assert CONFIG.max_joined_tokens == 3


#### Checks that a broken rules file raises ValueError naming the problem.
#### Needs tmp_path: pytest's temporary folder; change: function editing the parsed
#### repository file; message: expected part of the error.
#### Writes the edited copy of rules.yaml and loads it.
#### Returns nothing.
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.pop("max_joined_tokens"), "missing keys"),
        (lambda d: d.update(extra=1), "unknown keys"),
        (lambda d: d["points"].pop("in_path_short"), "'points' must define"),
        (lambda d: d["points"].update(homoglyph=150), "points.homoglyph"),
        (lambda d: d["points"].update(homoglyph=True), "points.homoglyph"),
        (lambda d: d.update(min_name_length=0), "min_name_length"),
        (lambda d: d.update(similarity_threshold="high"), "must be a number"),
        (lambda d: d.update(similarity_threshold=1.5), "must be 0-1"),
    ],
)
def test_broken_rules_file_is_rejected(
    tmp_path: Path, change: Callable[[dict], object], message: str
):
    ## Parsed repository rules file.
    data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    change(data)
    ## Location of the edited copy.
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_config(path)


#### Checks that a file that is not a mapping is rejected.
#### Needs tmp_path: pytest's temporary folder.
#### Returns nothing.
def test_rules_file_must_be_mapping(tmp_path: Path):
    ## Location of the list-shaped file.
    path = tmp_path / "rules.yaml"
    path.write_text("- homoglyph\n", encoding="utf-8")

    with pytest.raises(ValueError, match="expected a mapping"):
        load_config(path)
