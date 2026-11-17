# Changelog

## Changed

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
- Se agrega `ARCHITECTURE.md` con responsabilidades, recorrido del dato y cobertura de todos los módulos por capas. A06 comprueba importaciones absolutas, locales y relativas, cobertura exacta y excepciones vigentes; se retira el marcador salteado. Se actualiza el estado de `AGENTS.md`. Desvíos documentados: se usan los módulos reales `ratings`, `prompts` y `parsing` en lugar de crear `perfiles`, `escalas` o `ingesta`; `pipeline` queda en salida y orquestación. Se conservan únicamente las excepciones `agent → validation` y `agent → store`, sin reorganizar código.
- README con instalación y ejecución sin make desde PowerShell o bash, equivalencias de comandos, proveedores y recorrido Docker. Poppler es opcional salvo para reproducir EXP-001.
- Se agrega Git a la imagen y se documenta el montaje de `.git/` en solo lectura para ejecutar la suite completa. Verificación en clon limpio de Windows y Docker: 71 passed, 12 skipped; lint y ayuda de la CLI correctos.
- CI en PR y push a `main`: instala dependencias bloqueadas y ejecuta lint y tests rápidos en Ubuntu, sin secretos ni llamadas a modelos. Falta verificar la ejecución y duración reales en GitHub.
- Los tests saltean el corpus en CI y los recursos locales ausentes; los datos malformados siguen fallando.
- Tests de reglas del repositorio para importaciones, acceso al ground truth, identificadores concretos, archivos versionados y dependencias. El control de capas queda pendiente hasta definir la arquitectura.
- Se centralizan las rutas de evaluación y se retiran del índice los datos y detalles de EXP-001, conservando las copias locales, la ficha del experimento y la historia.
- Cierre del arnés. `AGENTS.md` deja de nombrar lo que no existe (`docs/decisiones_pendientes.md`, `docs/planes/`) y ya no manda a leer este archivo: el CHANGELOG pasa a ser un registro interno que se escribe al cerrar, y lo que el agente lee en cada sesión es `docs/memoria.md`. `CLAUDE.md` ya no nombra el subagente `spec-reviewer`. `README.md` y `ARCHITECTURE.md` dejan de citar ids del plan (A06, A13). Desvíos del plan: se descartan A09 (subagente revisor: sobreingeniería para este tamaño), A11 (no se trae el registro de decisiones del otro repo; su función pasa a «Abierto» de la memoria) y A14 (planes dentro del repo: volumen que no se mantiene); A08 se reduce a permisos, sin hook `Stop` ni bloqueo de commit y push; A10 se reduce a `specs/README.md`, con specs que se borran al cerrarlas, y `SPECS.md` no se mueve.

## Removed

- Salen del repo `.conversation/` y `.agents/`, los restos de Replit: 36 archivos, entre ellos 7 PDF y 14 PNG. No se rescató nada; ningún otro archivo los referenciaba, salvo `.gitignore` y `AGENTS.md`, que los nombran para que no vuelvan. La historia de git no se reescribe: los PDF siguen en los commits viejos. Desvío de la spec: esa deuda no quedó anotada en `docs/planes/deuda_tecnica.md` porque `docs/` todavía no existe; la anota A14 cuando cree el archivo.

## Added

- `docs/memoria.md`: fallos que no hay que repetir y dudas abiertas, con tope de 60 líneas. Arranca vacía.
- `specs/README.md`: formato de una spec y la regla de borrarla al cerrarla.
- `backend/tests/test_docs.py`: las rutas, los subcomandos `oversaight` y los objetivos de `make` que nombran `AGENTS.md`, `CLAUDE.md`, `ARCHITECTURE.md`, `README.md`, `specs/README.md` y `docs/memoria.md` tienen que existir; la memoria no pasa del tope ni suma secciones. No comprueba lo que está bajo `data/`, `runs/` y `artifacts/`.
- `.claude/settings.json`: Claude Code no puede leer `.env` y no pide permiso para los tests rápidos, `ruff` y los comandos de git de solo lectura. Falta probarlo en una sesión nueva.
- `SPECS.md` con el contrato y el recorrido que el programa implementa.
- `AGENTS.md` con las reglas para trabajar en este repositorio.
- `CLAUDE.md`, que importa `AGENTS.md` y suma solo lo propio de Claude Code (modo plan, subagente `spec-reviewer`, `/clear` entre specs).
- El `README.md` indica cómo correr con OpenAI, OpenRouter, Gemini u Ollama, y cómo definir la clave en la terminal.
- `ruff` como dependencia de desarrollo, con `line-length = 110` y las reglas `E`, `F`, `I`, `B` y `UP` en `[tool.ruff]` de `backend/pyproject.toml`. No se reformateó código: los 89 errores que ya había (69 `E501`, 7 `I001`, 5 `UP037`, 4 `UP017`, 3 `UP035`, 1 `B905`) quedan anotados en `per-file-ignores`, por archivo y por regla (18 archivos), y `uv run --directory backend ruff check` termina en 0.
