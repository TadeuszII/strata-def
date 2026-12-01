import hashlib
from pathlib import Path

import pytest
from strata_def_core.resources import (
    confusables_fingerprint,
    load_confusables,
    resources_dir,
)

## Fewest entries expected in the Unicode confusables data; version 18.0.0 has 6712.
MIN_CONFUSABLES_COUNT = 6000

## Header and two valid data lines in the layout of confusables.txt, the base of broken files.
VALID_LINES = [
    "# confusables.txt",
    "",
    "0430 ;\t0061 ;\tMA\t# ( \u0430 \u2192 a ) CYRILLIC SMALL LETTER A \u2192 LATIN SMALL LETTER A",
    "006D ;\t0072 006E ;\tMA\t# ( m \u2192 rn ) LATIN SMALL LETTER M \u2192 R, N",
]


#### Clears the cached confusables before and after every test.
#### Needs no parameters.
#### Calls load_confusables.cache_clear around the test, so a test that points
#### STRATA_RESOURCES_DIR elsewhere does not leak its data into other tests.
#### Returns nothing (yields once to run the test).
@pytest.fixture(autouse=True)
def _clear_caches():
    load_confusables.cache_clear()
    yield
    load_confusables.cache_clear()


#### Writes a confusables file into a temporary folder and points STRATA_RESOURCES_DIR to it.
#### Needs tmp_path: pytest's temporary folder; monkeypatch: pytest's environment patcher.
#### Returns a function that takes the lines of the file and writes confusables.txt with LF
#### line ends.
@pytest.fixture
def write_confusables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STRATA_RESOURCES_DIR", str(tmp_path))

    #### Writes the confusables file into the temporary resources folder.
    #### Needs lines: lines of the file without line ends; encoding: text encoding, UTF-8 by
    #### default.
    #### Returns the path of the written file.
    def write(lines: list[str], encoding: str = "utf-8") -> Path:
        ## Location of the file in the temporary folder.
        path = tmp_path / "confusables.txt"
        path.write_bytes(("\n".join(lines) + "\n").encode(encoding))
        return path

    return write


#### Checks that the repository data loads and has thousands of entries.
#### Needs no parameters.
#### Loads the real confusables.txt and counts the source characters.
#### Returns nothing.
def test_load_confusables_reads_repository_file():
    ## Mapping read from resources/confusables.txt.
    confusables = load_confusables()

    assert len(confusables) >= MIN_CONFUSABLES_COUNT
    assert all(len(source) == 1 and target for source, target in confusables.items())


#### Checks prototypes known from the repository data.
#### Needs no parameters.
#### Looks up characters whose lines were read in confusables.txt by hand: Cyrillic a
#### (U+0430) gives Latin "a", "m" gives "rn", digit one and capital I give small "l", digit
#### zero gives capital "O"; "l" itself is a prototype and has no entry.
#### Returns nothing.
def test_load_confusables_known_mappings():
    ## Mapping read from resources/confusables.txt.
    confusables = load_confusables()

    assert confusables["\u0430"] == "a"
    assert confusables["\u0440"] == "p"
    assert confusables["m"] == "rn"
    assert confusables["1"] == "l"
    assert confusables["I"] == "l"
    assert confusables["0"] == "O"
    assert "l" not in confusables


#### Checks that the repository file keeps LF line ends, as .gitattributes requires.
#### Needs no parameters.
#### Reads the raw bytes of resources/confusables.txt and looks for a carriage return.
#### Returns nothing.
def test_confusables_file_has_lf_line_ends():
    assert b"\r" not in (resources_dir() / "confusables.txt").read_bytes()


#### Checks that comment lines, empty lines and a BOM are skipped.
#### Needs write_confusables: fixture writing a temporary confusables file.
#### Writes the valid lines encoded with a UTF-8 BOM and loads them.
#### Returns nothing.
def test_load_confusables_skips_comments_and_bom(write_confusables):
    write_confusables(VALID_LINES, encoding="utf-8-sig")

    assert load_confusables() == {"\u0430": "a", "m": "rn"}


#### Checks that every broken data line is rejected with the file name and line number.
#### Needs write_confusables: fixture writing a temporary confusables file; line: the broken
#### data line, appended as line 5 after the valid lines; message: text expected in the error.
#### Writes the file, loads it and matches the error message.
#### Returns nothing.
@pytest.mark.parametrize(
    ("line", "message"),
    [
        pytest.param(
            "0430 ;\t0061\t# two fields", "expected 'source ; target ; type'", id="fields"
        ),
        pytest.param("0430 ;\t0061 ;\tSL\t# old type", "unsupported type 'SL'", id="type"),
        pytest.param("04ZZ ;\t0061 ;\tMA\t# not hex", "invalid code point", id="hex"),
        pytest.param("110000 ;\t0061 ;\tMA\t# out of range", "invalid code point", id="range"),
        pytest.param("0430 0431 ;\t0061 ;\tMA\t# two sources", "one source", id="source"),
        pytest.param("0430 ;\t ;\tMA\t# empty target", "one source", id="target"),
    ],
)
def test_load_confusables_rejects_broken_line(write_confusables, line: str, message: str):
    ## Location of the written file, expected at the start of the message.
    path = write_confusables([*VALID_LINES, line])

    ### Loading the broken file must fail.
    with pytest.raises(ValueError, match=message) as error:
        load_confusables()
    assert str(error.value).startswith(f"{path}:5:")


#### Checks that the fingerprint is the shortened SHA-256 of the raw file bytes.
#### Needs no parameters.
#### Hashes resources/confusables.txt directly and compares the first 12 hex characters.
#### Returns nothing.
def test_confusables_fingerprint_hashes_file_bytes():
    ## Raw bytes of the repository file.
    raw = (resources_dir() / "confusables.txt").read_bytes()

    assert confusables_fingerprint() == hashlib.sha256(raw).hexdigest()[:12]
