# Layer template

How to create a new layer from the template:

1. Copy the folder `layers/_template` as `layers/<layer_id>`.
2. Rename the package `src/layer_template` to `src/<layer_id>` and fix the imports in `tests/`.
3. Fill in `layer.yaml` (id, name, part, role, version, needs, description, reason codes).
4. Fill in `pyproject.toml`: the distribution name `strata-def-layer-<name>` and the package
   path in `[tool.hatch.build.targets.wheel]`.
5. Write the `assess` function in `src/<layer_id>/layer.py` and the tests in `tests/`.
6. In `pyproject.toml` in the repository root, add `layers/<layer_id>` to `members` in
   `[tool.uv.workspace]`, and the distribution name to `dependencies` and `[tool.uv.sources]`
   (`{ workspace = true }`), just like `strata-def-layer-template`.
7. In `[tool.importlinter]` in `pyproject.toml` in the repository root, add `<layer_id>` to
   `root_packages` and to the modules of contract 1 ("Layers do not import each other",
   `modules`) and contract 2 ("Layers do not decompose URLs themselves", `source_modules`),
   and to `source_modules` of the contract "Layers do not import services" (a layer does not
   import services), and also to `forbidden_modules` of the contracts "Contracts depend on
   nothing else in the system", "Core does not import layers or services" and "Aggregator does
   not import layers" (the aggregator gets layers as a parameter and never imports them).
   Only the API adds layers to the running system: add a `LayerEntry` entry in
   `services/api/src/strata_def_api/app.py` (the template `layer_template` is not added there).
8. Run `uv sync`, `uv run pytest` and `uv run lint-imports`.
