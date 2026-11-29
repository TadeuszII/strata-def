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
7. Uruchom `uv sync` i `uv run pytest`.
