# Changelog

## Unreleased

### A07 · Integración continua

- Se agrega `.github/workflows/ci.yml`: PR y push a `main`, un job Ubuntu con límite de tres minutos,
  setup-uv 10.3.1, uv 0.13.7, Python según `backend/.python-version` y caché por `backend/uv.lock`.
  Instala con `--frozen` y ejecuta lint y tests rápidos, sin secretos ni llamadas a modelos.
- Los tests `corpus` se saltean explícitamente con `CI=true`; en local conservan la condición de PDF
  disponibles. Los fixtures `gt` y `manifest` se saltean por recurso faltante, con rutas en los motivos;
  los datos presentes pero malformados siguen fallando. El score end-to-end requiere ambos fixtures.
- Se agregan pruebas aisladas de skips, ejecución local con PDF, datos malformados y disponibilidad
  independiente de recursos. Verificación: lint pasa; suite local: 72 passed, 11 skipped; copia temporal
  con Git, sin `data/` y con `CI=true`: 71 passed, 12 skipped. Lockfile vigente y sync frozen en dry-run
  sin cambios. Las verificaciones locales usan el entorno existente (`uv run --no-sync`).
- Decisiones acordadas: no se configura protección de merges; los skips son por recurso y `corpus`
  se saltea en CI aunque existan PDF. Pendiente publicar el PR y verificar `gh pr checks` y la duración
  real en GitHub, también con caché fría. No se hicieron commits ni push.

### A06 · Reglas del repositorio (parcial hasta A13)

- Se agrega `backend/tests/test_repo_rules.py`: importaciones de OpenAI, referencias al ground truth,
  CUIT y doc_id concretos, archivos versionados y cotas de dependencias, con mensajes correctivos.
  Sin manifiesto local se saltea solamente el control de doc_id.
- Las rutas de evaluación se centralizan en `evaluation/dataset.py` sin cambiar los argumentos ni los
  valores predeterminados de la CLI. Se ajusta la referencia documental del catálogo y se reemplaza
  el CUIT concreto del ejemplo de `store.py` por un marcador descriptivo.
- Se retiran del índice 13 archivos de `data/` y los dos detalles de EXP-001; se conservan las copias
  locales, el README del experimento y la historia. El test impide versionarlos nuevamente.
- Desvíos acordados: el control de capas queda explícitamente salteado hasta A13, que deberá
  implementarlo y ejecutar A06 completo. Se amplía la regla de archivos a los datos y resultados
  excluidos por A03. No se crean las estructuras documentales de A11 ni A14.

### Changed

- Queda un solo pipeline: `agent/`, con el contrato v0.2.
- Se retiraron el MVP de `workflow/` (EBITDA y cambio de nota), la app de Replit y la API que no usaba ese pipeline.
- La sección 6.2 de la arquitectura describe el contrato de `agent/oversaight_agent/schema.py`.
- `make clean-runs` borra `runs/` y deja en su lugar las fichas de `reports/experimentos/`.
- `AGENTS.md` pasa a ser un mapa del repo: estado, cómo se trabaja, comandos con `uv`, reglas, dónde está cada cosa y gotchas. Ya no prohíbe una UI ni una API; suma no recuperar nada de Replit y que PDF y resultados viven fuera de git. Nombra archivos y comandos que todavía no existen (`ARCHITECTURE.md`, `specs/`, `docs/`, los tests de reglas, `ruff`, `slow`, `OVERSAIGHT_DATA_DIR`) y lo avisa en «Estado».
- `.gitignore` pasa a ser de Python: sale el bloque de Node/Nx y quedan ignorados el entorno y las cachés, `.env`, `.claude/settings.local.json`, `*.sqlite`, `data/` entera y cualquier `*.pdf`, `runs/`, `artifacts/`, `reports/tablas/`, `reports/figs/`, los restos de Replit y, en cada ficha de `reports/experimentos/`, todo salvo su `README.md`. Los datos viven fuera de git: `data/corpus/manifest.csv` y `data/ground_truth/` dejan de ser archivos que se versionan, y `AGENTS.md` y `README.md` lo dicen. Siguen en git, hasta que se quiten, `.conversation/`, `.agents/`, lo que ya estaba en `data/` y los `anotacion_manual.md` y `evaluacion.md` de EXP-001.

- El repo se ordena por lenguaje: todo lo de Python pasa a `backend/` y la raíz queda sin `pyproject.toml`, para que lo web entre después como `frontend/`. `agent/oversaight_agent/` pasa a `backend/src/oversaight_agent/`, `agent/tests/` a `backend/tests/`, `agent/scripts/` a `backend/scripts/` y `agent/README.md` a `backend/README.md`; `agent/` deja de existir. Hay un solo `pyproject.toml`, `backend/pyproject.toml`, con su `uv.lock` al lado: deja de haber workspace de `uv`, el proyecto se llama `oversaight-agent` y las dependencias de desarrollo (`pytest`, `openpyxl`, `ruff`) quedan en un único grupo `dev`. No cambian el nombre de importación `oversaight_agent` ni el comando `oversaight`. Los comandos pasan a `uv sync --project backend`, `uv run --project backend oversaight …` y `uv run --directory backend pytest -q`; `Makefile`, `Dockerfile`, `AGENTS.md`, `README.md`, `SPECS.md` y la ficha de EXP-001 usan las rutas nuevas. `cli.py` busca la raíz del repo un nivel más arriba. Desvío de la spec A05, que mantenía un `pyproject.toml` en la raíz y otro en `agent/`.
- Python 3.13: `requires-python` pasa de `>=3.11` (el de `agent/`) a `>=3.13`, y se suma `.python-version` con `3.13`.
- La configuración de pytest pasa de `agent/pytest.ini` a `[tool.pytest.ini_options]` de `backend/pyproject.toml`, con el marker `slow` y `addopts = "-m 'not slow'"`. Todavía no hay tests `slow`: `pytest -m slow` no selecciona ninguno y termina en 5.
- `AGENTS.md` deja de listar `ruff` y el marker `slow` entre lo que todavía no existe, explica la estructura `backend/` + `frontend/` (este último todavía no existe) y suma la regla de un solo `pyproject.toml` de Python.

### Removed

- Salen del repo `.conversation/` y `.agents/`, los restos de Replit: 36 archivos, entre ellos 7 PDF y 14 PNG. No se rescató nada; ningún otro archivo los referenciaba, salvo `.gitignore` y `AGENTS.md`, que los nombran para que no vuelvan. La historia de git no se reescribe: los PDF siguen en los commits viejos. Desvío de la spec: esa deuda no quedó anotada en `docs/planes/deuda_tecnica.md` porque `docs/` todavía no existe; la anota A14 cuando cree el archivo.

### Added

- `SPECS.md` con el contrato y el recorrido que el programa implementa.
- `AGENTS.md` con las reglas para trabajar en este repositorio.
- `CLAUDE.md`, que importa `AGENTS.md` y suma solo lo propio de Claude Code (modo plan, subagente `spec-reviewer`, `/clear` entre specs).
- El `README.md` indica cómo correr con OpenAI, OpenRouter, Gemini u Ollama, y cómo definir la clave en la terminal.
- `ruff` como dependencia de desarrollo, con `line-length = 110` y las reglas `E`, `F`, `I`, `B` y `UP` en `[tool.ruff]` de `backend/pyproject.toml`. No se reformateó código: los 89 errores que ya había (69 `E501`, 7 `I001`, 5 `UP037`, 4 `UP017`, 3 `UP035`, 1 `B905`) quedan anotados en `per-file-ignores`, por archivo y por regla (18 archivos), y `uv run --directory backend ruff check` termina en 0.
