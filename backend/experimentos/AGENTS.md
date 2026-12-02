# Experimentos

Paquete congelado: B1, B1.5, B2, B2b, el agente y la ingesta de EXP-001 a EXP-003 ([`SPECS.md`](../../SPECS.md)).

- No cambia, salvo un fallo que impida reproducir una ficha de `reports/experimentos/`: se arregla y se anota en
  esa ficha. Lo nuevo va al sistema (`backend/src/oversaight/`), que no importa este paquete ni lo importa.
- Sus tests (`uv run pytest -q backend/experimentos/tests`) se corren solo si se cambia algo de este paquete o de
  `config/experimentos/`.
- El contrato v0.3 (`src/oversaight_experimentos/schema.py`) no cambia.
- No recrees `workflow/`.
- Una ficha por experimento en `reports/experimentos/`; su `README.md` va a git y no se borra.
- Ground truth: [`GUIA_GROUND_TRUTH.md`](GUIA_GROUND_TRUTH.md). Corpus y ground truth en `data/experimentos/` (local).
- Ejemplo de script: `uv run python backend/experimentos/scripts/compare_manual_annotation.py --help`.
