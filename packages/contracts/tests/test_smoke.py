import importlib


#### Checks that the contracts package is installed and importable.
#### Needs no parameters; relies on the workspace environment created by `uv sync`.
#### Imports strata_def_contracts by name and compares the module name.
#### Returns nothing.
def test_contracts_package_imports():
    ## Module object of the imported contracts package.
    module = importlib.import_module("strata_def_contracts")

    assert module.__name__ == "strata_def_contracts"
