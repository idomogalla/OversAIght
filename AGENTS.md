# OversAIght

Extrae de informes de calificación crediticia (PDF) las notas, los indicadores y los factores, con la página y la
cita de cada dato, y emite alertas cuando algo cambia entre dos informes del mismo emisor. Este archivo es un
mapa: el detalle está en los archivos que enlaza.

## Estado
- Workspace de uv con dos miembros. **Experimentos** (`backend/experimentos/`, CLI `oversaight-exp`): B1, B1.5,
  B2, B2b, el agente y la ingesta de EXP-001 a EXP-003, congelado ([`SPECS.md`](SPECS.md)). - **Sistema** (`backend/src/oversaight/`, CLI `oversaight`): `descargar` (informes nuevos de la CNV), `ingestar`, `extraer`
  (escribe en la base SQLite), `completar` (completa con un LLM lo `null` o con incidencia, todo pendiente), `cargar`,
  `evaluar` (mide una corrida contra el ground truth) y `monitorear`
  (agente LangGraph de alertas por downgrade), más revisión humana HITL (`revision/`) e interfaz web (`frontend/`,
  Streamlit sobre `oversaight.revision`). Si falta algo de los comandos, avisá: no lo improvises.

## Cómo se trabaja
- Una spec por sesión, con el proceso de `specs/README.md`: parate, revisión previa y plan, tests, verificación y
  cierre. Antes, leé `docs/memoria.md`.
- Hacé solo lo que pide la spec, sin parámetros, opciones ni validaciones de más. Lo que falte o te haga dudar va
  a «Abierto» de `docs/memoria.md`, y seguís sin hacerlo.
- Lo nuevo va al sistema. Experimentos no cambia, salvo un fallo que impida reproducir una ficha (se anota en ella).
  No recrees `workflow/`.
- En el mismo cambio, actualizá la fila de `DISTANCIA.md` y, si cambia lo que el programa hace, `SPECS.md`. La
  arquitectura de `assets/` es la propuesta: no la reescribas para que describa el código.
- Al cerrar, `CHANGELOG.md` va por tema y sin ids de spec ni cifras de corridas: si el tema ya tiene entrada, se
  edita esa entrada. Las cifras y los desvíos van a `specs/CHANGELOG.md`.
- Un script de un solo uso (migración, importación) no entra al repo: correlo desde una carpeta temporal y anotá en
  `CHANGELOG.md` qué hizo.
- Si una corrida falla, el cambio siguiente agrega solo lo que esa falla pide.
- Si cambiás un archivo que cambia lo que se extrae o se ingiere y no está en `deploy/rutas-*.txt`, sumalo: el
  deploy del servidor reextrae o marca «falta ingestar» según esas listas.
- Terminaste cuando pasa entera la «Verificación» de la spec: mostrá la salida de los comandos.
- Commits, tags y push los pide la persona. Idioma: español en código, comentarios y documentación.

## Comandos
Siempre `uv run`, desde la raíz; nunca `pip` ni `python` suelto, y sin `&&` (PowerShell 5.1 no lo acepta).

| Para | Comando |
|---|---|
| Instalar (Docling en CPU / GPU / UI) | `uv sync --all-packages` (`--extra cpu` / `--extra cuda` / `--extra ui`) |
| Tests rápidos (sin red ni LLM) | `uv run pytest -q` y `uv run pytest -q backend/experimentos/tests` |
| Tests lentos | `uv run pytest -q -m slow backend/experimentos/tests` |
| Lint | `uv run ruff check` |
| Interfaz web HITL | `uv run --no-sync streamlit run frontend/app.py` |
| CLI | `uv run oversaight --help` / `uv run oversaight-exp --help` |
| Un script | `uv run python backend/experimentos/scripts/compare_manual_annotation.py --help` |
| Dependencia nueva | `uv add <paquete>` (`--dev` si es de desarrollo) |

Los tests marcados `corpus` se saltean solos si no están los PDF.

**Los comandos largos o pagos los corre la persona:** la ingesta completa (`oversaight ingestar --all`,
`oversaight-exp parsear --all`) o con GPU, todo lo que llama a un LLM (`oversaight-exp predict` con `zero_shot`,
`zero_shot_pdf` o `agent`; `oversaight-exp ingest`; `oversaight completar`; `oversaight monitorear`), la descarga de la CNV (`oversaight descargar`, usa red),
Docker y los tests lentos. Dejá el comando exacto y seguí
desde su salida. Vos corrés los tests rápidos y lo que no usa red ni GPU.

## Reglas
- La clave va solo en el entorno: nunca en código, notebooks, commits ni en el chat, y no la imprimas.
- Dato faltante: `null`. Nunca inventes valores, páginas ni citas.
- No cambies el pedido de extracción para que un número de evaluación quede mejor.
- **El holdout no se usa** (`split = holdout` del catálogo, [`docs/particion.md`](docs/particion.md)): no abras sus
  PDF, artefactos, extracciones ni filas de la base, ni lo midas, salvo en la medición final que pida la persona.
  Del benchmark (`test`) mirá solo el número de `evaluar`.
- El contrato v0.3 (`backend/experimentos/src/oversaight_experimentos/schema.py`) no cambia; el del sistema (0.2,
  `backend/src/oversaight/schema.py`), solo si lo pide una spec.
- Fuera de git, porque traen texto de los informes o secretos (`artifacts/` y el ground truth del sistema se comparten copiando la carpeta desde el Drive): `data/` entera, PDF, `runs/`, `artifacts/`, bases SQLite, `.env` y `reports/` salvo el `README.md`
  de cada ficha de `reports/experimentos/` (no las borres). `uv.lock` sí se versiona. Las carpetas se cambian con `OVERSAIGHT_DATA_DIR`,
  `OVERSAIGHT_RUNS_DIR` y `OVERSAIGHT_BASE` ([`README.md`](README.md)).
- Los tests comprueban el resto, y su mensaje dice cómo corregirlo: capas e imports (solo `llm.py` importa
  `openai` y `langchain_openai`; ningún CUIT ni `doc_id` concreto; el sistema y experimentos no se importan), quién lee el ground truth,
  archivos versionados, cotas de versión (`backend/tests/test_repo_rules.py`), las reglas del sistema
  (`ARCHITECTURE.md`, `backend/src/oversaight/ruff.toml`) y que las rutas y comandos de la documentación existan y
  `docs/memoria.md` no pase de 60 líneas (`backend/tests/test_docs.py`).

## Dónde está cada cosa
| Ruta | Qué es |
|---|---|
| [`SPECS.md`](SPECS.md) | Contrato v0.3 y lo que el programa hace hoy |
| `ARCHITECTURE.md` | Módulos, recorrido del dato, capas y reglas del sistema |
| `DISTANCIA.md` | Distancia entre la arquitectura propuesta y el programa |
| `specs/` | Specs pendientes, su proceso (`specs/README.md`) y su estado (`specs/CHANGELOG.md`) |
| `docs/memoria.md` | Fallos que no hay que repetir y dudas abiertas |
| `docs/particion.md` | Desarrollo, benchmark y holdout, sus reglas y los informes del holdout que falta anotar |
| [`CHANGELOG.md`](CHANGELOG.md) | Cambios del ground truth, del código y de la configuración. Se escribe al cerrar; no se lee |
| [`README.md`](README.md) | Instalación, datos, proveedores, clave y Docker |
| `backend/src/oversaight/base/README.md` | La base SQLite: tablas, relaciones, clave natural y vistas |
| `backend/tests/` | Reglas del repo y tests del sistema (`backend/tests/unitarios/`, `backend/tests/funcionamiento/`) |
| `data/corpus/manifest.csv` | Catálogo del sistema con hash y partición `dev`/`test`. Local |
| `data/experimentos/` | Corpus de los 126 y ground truth ([formato](backend/experimentos/GUIA_GROUND_TRUTH.md)). Local |
| `reports/experimentos/` | Una ficha por experimento |
| `deploy/` | Servidor: `compose.yaml`, túnel de Cloudflare, deploy de `main` y timers ([guía](deploy/README.md)) |
| `assets/` | Diseño largo, para humanos: no lo leas salvo que lo pida la spec |

## Gotchas
- **`pdftotext` tiene que ser el de poppler**, no el de xpdf (en Windows, el de Git suele estar primero). Sin
  poppler se usa `pdfplumber`, que da otro texto: no compares resultados entre extractores ([`README.md`](README.md)).
- **Windows:** leé y escribí archivos siempre con `encoding="utf-8"`; la consola puede no ser UTF-8.
- **`uv sync` es exacto:** sin `--all-packages` desinstala experimentos (y las reglas fallan); sin el extra,
  Docling y torch. Con GPU: `uv run --all-packages --extra cuda …`, o `uv run --no-sync …`.
- **La base local migra al escribir, no al leer:** antes de iterar una spec, ver el paso 2 de la revisión previa en
  `specs/README.md`.
