from pathlib import Path

import pytest
from pydantic import ValidationError
from strata_def_contracts import LayerManifest, Part, Role, load_manifest

## Example layer.yaml content from the task description.
MANIFEST_YAML = """\
id: url_brand
name: Marka w adresie
latin: Stratum nominis
part: I
role: assessor
version: 2.0.0
needs: []
description: >
  Compares the domain with protected brands using string similarity
  and homoglyph detection.
reason_codes:
  - url_brand.typosquat
  - url_brand.homoglyph
"""


#### Builds the manifest example as a dict.
#### Needs no parameters.
#### Mirrors MANIFEST_YAML field by field.
#### Returns a fresh dict that tests may modify.
@pytest.fixture
def manifest_example() -> dict[str, object]:
    return {
        "id": "url_brand",
        "name": "Marka w adresie",
        "latin": "Stratum nominis",
        "part": "I",
        "role": "assessor",
        "version": "2.0.0",
        "needs": [],
        "description": "Compares the domain with protected brands.",
        "reason_codes": ["url_brand.typosquat", "url_brand.homoglyph"],
    }


#### Checks that load_manifest reads the example layer.yaml.
#### Needs tmp_path: pytest temporary directory.
#### Writes the example to a file, loads it and compares the parsed fields.
#### Returns nothing.
def test_load_manifest_reads_example(tmp_path: Path):
    ## Path of the temporary layer.yaml file.
    path = tmp_path / "layer.yaml"
    path.write_text(MANIFEST_YAML, encoding="utf-8")

    ## Manifest loaded from the file.
    manifest = load_manifest(path)

    assert manifest.id == "url_brand"
    assert manifest.part is Part.I
    assert manifest.role is Role.ASSESSOR
    assert manifest.version == "2.0.0"
    assert manifest.needs == []
    assert manifest.description.startswith("Compares the domain")
    assert manifest.reason_codes == ["url_brand.typosquat", "url_brand.homoglyph"]


#### Checks that load_manifest rejects a file with a wrong field.
#### Needs tmp_path: pytest temporary directory.
#### Writes the example with an invalid id and expects a ValidationError naming the field.
#### Returns nothing.
def test_load_manifest_rejects_bad_file(tmp_path: Path):
    ## Path of the temporary layer.yaml file.
    path = tmp_path / "layer.yaml"
    path.write_text(MANIFEST_YAML.replace("id: url_brand", "id: Url-Brand"), encoding="utf-8")

    with pytest.raises(ValidationError, match="id"):
        load_manifest(path)


#### Checks that load_manifest rejects a file that is not a mapping.
#### Needs tmp_path: pytest temporary directory.
#### Writes a YAML list and expects a ValidationError.
#### Returns nothing.
def test_load_manifest_rejects_non_mapping(tmp_path: Path):
    ## Path of the temporary layer.yaml file.
    path = tmp_path / "layer.yaml"
    path.write_text("- url_brand\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_manifest(path)


#### Checks that each malformed manifest field is rejected.
#### Needs manifest_example: example dict fixture; field and value: the field to break and
#### its wrong value from the parametrize list.
#### Replaces one field and expects a ValidationError.
#### Returns nothing.
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "1brand"),
        ("id", "url-brand"),
        ("version", "2.0"),
        ("version", "v2.0.0"),
        ("needs", ["dns"]),
        ("part", "III"),
        ("role", "judge"),
        ("reason_codes", ["url_lexical.long_host"]),
        ("reason_codes", ["typosquat"]),
    ],
)
def test_manifest_rejects_bad_field(manifest_example: dict[str, object], field: str, value: object):
    with pytest.raises(ValidationError):
        LayerManifest.model_validate({**manifest_example, field: value})


#### Checks that needs accepts the snapshot dependency.
#### Needs manifest_example: example dict fixture.
#### Validates the example with needs: [snapshot].
#### Returns nothing.
def test_manifest_accepts_snapshot_need(manifest_example: dict[str, object]):
    ## Manifest of a layer that needs the page snapshot.
    manifest = LayerManifest.model_validate({**manifest_example, "needs": ["snapshot"]})

    assert manifest.needs == ["snapshot"]


#### Checks that the manifest has no time limit field.
#### Needs manifest_example: example dict fixture.
#### Adds a timeout field and expects it to be rejected as unknown.
#### Returns nothing.
def test_manifest_rejects_timeout_field(manifest_example: dict[str, object]):
    with pytest.raises(ValidationError):
        LayerManifest.model_validate({**manifest_example, "timeout_ms": 500})
