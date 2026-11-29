# Szablon warstwy

Jak utworzyć nową warstwę z szablonu:

1. Skopiuj folder `layers/_template` pod nazwę `layers/<layer_id>`.
2. Zmień nazwę pakietu `src/layer_template` na `src/<layer_id>` i popraw importy w `tests/`.
3. Uzupełnij `layer.yaml` (id, nazwa, część, rola, wersja, potrzeby, opis, kody powodów).
4. Uzupełnij `pyproject.toml`: nazwa dystrybucji `strata-def-layer-<nazwa>` oraz ścieżka
   pakietu w `[tool.hatch.build.targets.wheel]`.
5. Napisz funkcję `assess` w `src/<layer_id>/layer.py` i testy w `tests/`.
6. W `pyproject.toml` w korzeniu repo dopisz `layers/<layer_id>` do `members`
   w `[tool.uv.workspace]`, a nazwę dystrybucji do `dependencies` i `[tool.uv.sources]`
   (`{ workspace = true }`), tak jak `strata-def-layer-template`.
7. W `[tool.importlinter]` w `pyproject.toml` w korzeniu repo dopisz `<layer_id>` do
   `root_packages` oraz do modułów kontraktu 1 („Layers do not import each other”, `modules`)
   i kontraktu 2 („Layers do not decompose URLs themselves”, `source_modules`) oraz do
   `source_modules` kontraktu „Layers do not import services” (warstwa nie importuje
   usług), a także do `forbidden_modules` kontraktów „Contracts depend on nothing else in
   the system”, „Core does not import layers or services” i „Aggregator does not import
   layers” (agregator dostaje warstwy jako parametr, nigdy ich nie importuje).
   Warstwy do działającego systemu dodaje tylko API: dopisz wpis `LayerEntry` w
   `services/api/src/strata_def_api/app.py` (szablonu `layer_template` się tam nie dodaje).
8. Uruchom `uv sync`, `uv run pytest` i `uv run lint-imports`.
