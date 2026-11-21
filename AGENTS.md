# OversAIght

Extrae de informes de calificación crediticia (PDF) las notas, los indicadores y los factores, con la página y la
cita de cada dato, y emite alertas cuando algo cambia entre dos informes del mismo emisor.
Este archivo es un mapa: el detalle está en los archivos que enlaza.

## Estado
- Un solo pipeline, el paquete `oversaight-agent`, en `backend/`, con el contrato v0.3. Qué hace hoy: [`SPECS.md`](SPECS.md).
- Baselines B1 y B1.5 (`baselines/zero_shot.py`) y B2 (`baselines/deterministic.py`); corrieron en EXP-001.
- La ingesta con Docling ya entró (`oversaight parsear`). Todavía **no existe** `frontend/`.
- Docling se instala con `--extra cpu` (predeterminado) o `--extra cuda` (GPU).
  Si algo de esta lista te hace falta y no está, avisá: no lo improvises.
- No hagas commits, tags ni push por tu cuenta: los pide la persona.

## Cómo se trabaja
- Una spec por sesión, en el orden de `specs/` (proceso: `specs/README.md`). Si alguna anterior no figura cerrada
  u omitida en `specs/CHANGELOG.md`, pará y avisá. Hacé su revisión previa y proponé el plan antes de editar.
- Antes de empezar leé `docs/memoria.md`: fallos que no hay que repetir y dudas abiertas. El `CHANGELOG.md` de la
  raíz es un registro interno: no lo leas salvo que te lo pidan.
- Hacé solo lo que pide la spec. Si algo te parece necesario y no está, o tenés una duda, anotalo en «Abierto»
  de `docs/memoria.md` y seguí sin hacerlo.
- Un cambio de comportamiento va en el módulo que ya lo hace (`agent.py`, `validation.py`, `alerts.py`, `baselines/`). No abras un segundo paquete.
- En ese mismo cambio, actualizá la fila de `DISTANCIA.md` y, si cambia lo que el programa hace, `SPECS.md`. La arquitectura de `assets/` es la propuesta: no la reescribas para que describa el código.
- Sin parámetros, opciones ni validaciones que la spec no pida. Antes de escribir una función, buscá si ya existe.
- Tests: uno por criterio de aceptación, sin trampas ni relleno (`specs/README.md`). No pruebes la librería
  (pydantic, csv, logging), los valores por defecto ni los propios tests.
- Un script de un solo uso (migración, importación) no entra al repo: correlo desde una carpeta temporal y
  anotá en `CHANGELOG.md` qué hizo.
- Si la spec y el código se contradicen, manda el código (firmas, nombres de campos): anotá la diferencia.
- Terminaste cuando pasa completa la sección «Verificación» de la spec. Mostrá la salida de los comandos.
- Cerrá sumando a `CHANGELOG.md`, en su sección, los cambios del ground truth, de los `.py` y de la configuración,
  sin ids de spec. El cierre y los desvíos van a `specs/CHANGELOG.md`, con aviso si cambian otra spec pendiente.
- Si algo falló de verdad y encontraste la solución, sumá una línea a «No repetir» de `docs/memoria.md`.
- Idioma: código, comentarios, specs y documentación en español.
- Si una corrida falla, el cambio siguiente agrega solo lo que esa falla pide.

## Comandos
Siempre con `uv`; nunca `pip` ni `python` suelto. Todo se corre con `uv run`.

| Para                           | Comando                                                             |
|--------------------------------|---------------------------------------------------------------------|
| Instalar                       | `uv sync`                                                           |
| Instalar Docling (CPU / GPU)   | `uv sync --extra cpu` / `uv sync --extra cuda`                      |
| Tests rápidos (sin red ni LLM) | `uv run pytest -q`                                                  |
| Tests lentos                   | `uv run pytest -q -m slow`                                          |
| Un solo archivo de test        | `uv run pytest -q backend/tests/test_units.py`                      |
| Lint                           | `uv run ruff check`                                                 |
| CLI                            | `uv run oversaight --help`                                          |
| Un script                      | `uv run python backend/scripts/compare_manual_annotation.py --help` |
| Dependencia nueva              | `uv add <paquete>` (de desarrollo: sumar `--dev`)                   |

El proyecto Python vive en la raíz, al lado de los datos: `pyproject.toml`, `uv.lock`, `.python-version` y `.venv`
están acá, y el código en `backend/` (`src/`, `tests/`, `scripts/`). Lo web, cuando exista, irá en `frontend/`.
Todos los comandos se corren desde la raíz del repo y andan igual en PowerShell y en bash (sin `&&`, que PowerShell 5.1 no acepta).
Los tests marcados `corpus` se saltean solos si no están los PDF.

## Reglas
Las que dicen *(test)* las comprueba `backend/tests/test_repo_rules.py`; si falla, el mensaje dice cómo corregirlo.

- Un solo paquete. Un cambio de comportamiento va en el módulo que ya lo hace (`agent.py`, `validation.py`, `alerts.py`, `baselines/`). No abras un segundo paquete ni recrees `workflow/`.
- **Comandos largos o pagos los corre la persona**: la ingesta completa (`oversaight parsear --all`), todo lo que llame a un LLM (`oversaight predict` con `zero_shot`, `zero_shot_pdf` o `agent`; `oversaight ingest`) y los tests lentos. Dejá el comando exacto, esperá su salida y seguí desde ahí. Vos corrés los tests rápidos y lo que no usa red ni GPU.
- La clave va solo en el entorno. No la escribas en código, notebooks, commits ni en el chat, y no la imprimas.
- No versiones PDF, predicciones, `runs/`, `artifacts/` (se comparte copiando la carpeta), bases SQLite ni `.env`: contienen texto de los informes o secretos. *(test)*
- Los datos (`data/` entera: PDF, catálogo y ground truth) y los resultados de corridas viven fuera de git: no los agregues. La carpeta de los PDF se indica con `OVERSAIGHT_DATA_DIR` (por defecto `data/corpus/pdf/`) y la de corridas con `OVERSAIGHT_RUNS_DIR` (por defecto `runs/`).
- Todo `reports/` queda fuera de git salvo el `README.md` de cada ficha en `reports/experimentos/`. No borres esas fichas. *(test)*
- Solo `llm.py` importa `openai`. *(test)*
- En el paquete, solo `evaluation/` lee el ground truth; fuera del paquete, `backend/scripts/`. *(test)*
- Ningún CUIT ni `doc_id` de un informe concreto escrito en `backend/src/oversaight_agent/`. *(test)*
- Un módulo importa solo de su capa o de las anteriores; las capas están en `ARCHITECTURE.md`. *(test)*
- Hay un solo `pyproject.toml` de Python, el de la raíz: no agregues otro. Cada dependencia lleva cota de versión *(test)*; `uv.lock` se versiona.
- El contrato vive en `backend/src/oversaight_agent/schema.py`. No lo cambies salvo que la spec lo pida.
- No cambies el pedido de extracción para que un número de evaluación quede mejor.
- Dato faltante: `null`. Nunca inventes valores, páginas ni citas.
- Las rutas y comandos que nombran este archivo, `CLAUDE.md`, `ARCHITECTURE.md`, `README.md` y `SPECS.md` tienen que existir, y `docs/memoria.md` no pasa de 60 líneas. *(test: `backend/tests/test_docs.py`)*

## Dónde está cada cosa
| Ruta                            | Qué es                                                                                         |
|---------------------------------|------------------------------------------------------------------------------------------------|
| [`SPECS.md`](SPECS.md)          | Contrato v0.3 y recorrido que el programa implementa hoy                                       |
| `ARCHITECTURE.md`               | Qué hace cada módulo, el recorrido del dato y las capas                                        |
| `specs/`                        | Specs pendientes (se borran al cerrar), su proceso y su estado (`specs/CHANGELOG.md`, se lee)  |
| `docs/memoria.md`               | Fallos que no hay que repetir y dudas abiertas. Corta, con tope                                |
| [`CHANGELOG.md`](CHANGELOG.md)  | Cambios del ground truth, del código y de la configuración. Se escribe al cerrar; no se lee    |
| [`README.md`](README.md)        | Cómo correr con cada proveedor y cómo definir la clave                                         |
| `backend/src/oversaight_agent/` | El paquete: ingesta, parseo, agente, validación, router, historial, alertas, evaluación, CLI   |
| `backend/tests/`                | Tests rápidos; no llaman a APIs                                                                |
| `backend/scripts/`              | Validación del ground truth y comparaciones; fuera del pipeline                                |
| `data/corpus/manifest.csv`      | Catálogo de informes con hash y partición `dev`/`test`. Local, fuera de git                    |
| `data/ground_truth/`            | Local, fuera de git. Cinco CSV editables ([formato](backend/GUIA_GROUND_TRUTH.md))             |
| `reports/experimentos/`         | Una ficha por experimento (pregunta, configuración, cifras finales, comandos)                  |
| `assets/`                       | Diseño largo, para humanos. No lo leas salvo que lo pida la spec o `specs/README.md`          |

## Gotchas
- **`pdftotext` tiene que ser el de poppler**, no el de xpdf (`pdftotext -v` lo dice). El programa busca poppler en
  todo el PATH e ignora el de xpdf (en Windows, el de Git suele estar primero). Si no lo encuentra, avisa en el log
  y usa `pdfplumber` (o `pypdf`), que da otro texto: no compares resultados entre extractores. EXP-001 se reproduce con poppler 25.07.
- **Windows:** leé y escribí archivos siempre con `encoding="utf-8"`; la consola puede no ser UTF-8.
- **GPU:** con el extra `cuda` de torch instalado, un `uv run` o `uv sync` sin `--extra cuda` reinstala torch de
  CPU. Usá `uv run --extra cuda …`, o `uv run --no-sync …` para lo que no necesita cambiar el entorno.
