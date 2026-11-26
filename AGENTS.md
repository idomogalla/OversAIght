# OversAIght

Extrae de informes de calificación crediticia (PDF) las notas, los indicadores y los factores, con la página y la
cita de cada dato, y emite alertas cuando algo cambia entre dos informes del mismo emisor.
Este archivo es un mapa: el detalle está en los archivos que enlaza.

## Estado
- Workspace de uv con dos miembros. **Experimentos** (`backend/experimentos/`, CLI `oversaight-exp`), congelado:
  B1, B1.5, B2, B2b, el agente y la ingesta con Docling de EXP-001 a EXP-003. Qué hace: [`SPECS.md`](SPECS.md).
- **Sistema** (`backend/src/oversaight/`): el paquete final; hoy, la ingesta con Docling (`oversaight ingestar`), las reglas de extracción (`oversaight extraer`, que escribe en la base SQLite) y la recarga de la base (`oversaight cargar --run <run_id>`). Todavía **no existe** `frontend/`.
- Docling se instala con `--extra cpu` (predeterminado) o `--extra cuda` (GPU), siempre con `--all-packages`.
  Si algo de esta lista te hace falta y no está, avisá: no lo improvises.
- No hagas commits, tags ni push por tu cuenta: los pide la persona.

## Cómo se trabaja
- Una spec por sesión, en el orden de `specs/` (proceso: `specs/README.md`). Si alguna anterior no figura cerrada
  u omitida en `specs/CHANGELOG.md`, pará y avisá. Hacé su revisión previa y proponé el plan antes de editar.
- Antes de empezar leé `docs/memoria.md`: fallos que no hay que repetir y dudas abiertas. El `CHANGELOG.md` de la
  raíz es un registro interno: no lo leas salvo que te lo pidan.
- Hacé solo lo que pide la spec. Si algo te parece necesario y no está, o tenés una duda, anotalo en «Abierto»
  de `docs/memoria.md` y seguí sin hacerlo.
- El comportamiento nuevo va en el paquete del sistema; experimentos no cambia (`ARCHITECTURE.md`).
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
| Instalar                       | `uv sync --all-packages`                                                        |
| Instalar Docling (CPU / GPU)   | `uv sync --all-packages --extra cpu` / `--extra cuda`                           |
| Tests rápidos (sin red ni LLM) | `uv run pytest -q` (reglas) y `uv run pytest -q backend/experimentos/tests`     |
| Tests lentos                   | `uv run pytest -q -m slow backend/experimentos/tests`                           |
| Un solo archivo de test        | `uv run pytest -q backend/experimentos/tests/test_units.py`                     |
| Lint                           | `uv run ruff check`                                                             |
| CLI (experimentos / sistema)   | `uv run oversaight-exp --help` / `uv run oversaight --help`                     |
| Un script                      | `uv run python backend/experimentos/scripts/compare_manual_annotation.py --help` |
| Dependencia nueva              | `uv add <paquete>` (de desarrollo: sumar `--dev`)                   |

El workspace vive en la raíz, al lado de los datos: `pyproject.toml`, `uv.lock`, `.python-version` y `.venv`. El
sistema está en `backend/src/`, las reglas del repo en `backend/tests/` y experimentos en `backend/experimentos/`.
Todos los comandos se corren desde la raíz del repo y andan igual en PowerShell y en bash (sin `&&`, que PowerShell 5.1 no acepta).
Los tests marcados `corpus` se saltean solos si no están los PDF.

## Reglas
Las que dicen *(test)* las comprueba `backend/tests/test_repo_rules.py`; si falla, el mensaje dice cómo corregirlo.

- Dos miembros del workspace: experimentos no cambia, salvo un fallo que impida reproducir una ficha (se anota en la ficha); el comportamiento nuevo va en el paquete del sistema. No recrees `workflow/`.
- **Comandos largos o pagos los corre la persona**: la ingesta completa (`oversaight-exp parsear --all`, `oversaight ingestar --all`) o con GPU, todo lo que llame a un LLM (`oversaight-exp predict` con `zero_shot`, `zero_shot_pdf` o `agent`; `oversaight-exp ingest`), Docker y los tests lentos. Dejá el comando exacto, esperá su salida y seguí desde ahí. Vos corrés los tests rápidos y lo que no usa red ni GPU.
- La clave va solo en el entorno. No la escribas en código, notebooks, commits ni en el chat, y no la imprimas.
- No versiones PDF, predicciones, `runs/`, `artifacts/` (se comparte copiando la carpeta), bases SQLite ni `.env`: contienen texto de los informes o secretos. *(test)*
- Los datos (`data/` entera: PDF, catálogo y ground truth) y los resultados de corridas viven fuera de git: no los agregues. La carpeta de los PDF se indica con `OVERSAIGHT_DATA_DIR` (por defecto `data/corpus/pdf/` en el sistema y `data/experimentos/corpus/pdf/` en experimentos) la de corridas con `OVERSAIGHT_RUNS_DIR` (por defecto `runs/`) y la base SQLite del sistema con `OVERSAIGHT_BASE` (por defecto `artifacts/base/oversaight.sqlite`).
- Todo `reports/` queda fuera de git salvo el `README.md` de cada ficha en `reports/experimentos/`. No borres esas fichas. *(test)*
- En los dos paquetes: solo `llm.py` importa `openai`, ningún CUIT ni `doc_id` concreto, y cada módulo importa solo de su capa o de las anteriores (tablas de cada paquete en `ARCHITECTURE.md`). *(test)*
- El ground truth lo leen solo `evaluation/` y `scripts/` de experimentos; en el sistema, ninguno todavía. *(test)*
- El sistema sigue además sus reglas de tamaño, docstrings, seguridad y trazabilidad (`ARCHITECTURE.md`, `backend/src/oversaight/ruff.toml`) y no importa experimentos, ni experimentos a él. *(test)*
- Un `pyproject.toml` por miembro del workspace, cada dependencia con cota de versión *(test)*; `uv.lock` se versiona.
- El contrato v0.3 vive en `backend/experimentos/src/oversaight_experimentos/schema.py`. No lo cambies. El del sistema (0.2, `backend/src/oversaight/schema.py`) cambia solo si lo pide una spec.
- No cambies el pedido de extracción para que un número de evaluación quede mejor.
- Dato faltante: `null`. Nunca inventes valores, páginas ni citas.
- Las rutas y comandos que nombran este archivo, `CLAUDE.md`, `ARCHITECTURE.md`, `README.md`, `SPECS.md`, `specs/README.md` y `docs/memoria.md` tienen que existir, y `docs/memoria.md` no pasa de 60 líneas. *(test: `backend/tests/test_docs.py`)*

## Dónde está cada cosa
| Ruta                            | Qué es                                                                                         |
|---------------------------------|------------------------------------------------------------------------------------------------|
| [`SPECS.md`](SPECS.md)          | Contrato v0.3 y recorrido que el programa implementa hoy                                       |
| `ARCHITECTURE.md`               | Qué hace cada módulo, el recorrido del dato y las capas                                        |
| `specs/`                        | Specs pendientes (se borran al cerrar), su proceso y su estado (`specs/CHANGELOG.md`, se lee)  |
| `docs/memoria.md`               | Fallos que no hay que repetir y dudas abiertas. Corta, con tope                                |
| [`CHANGELOG.md`](CHANGELOG.md)  | Cambios del ground truth, del código y de la configuración. Se escribe al cerrar; no se lee    |
| [`README.md`](README.md)        | Cómo correr con cada proveedor y cómo definir la clave                                         |
| `backend/src/oversaight/`       | El paquete del sistema (hoy, ingesta, reglas y base SQLite; lo construyen las specs de la fase D)                 |
| `backend/tests/`                | Reglas del repo y tests del sistema (`backend/tests/unitarios/`, `backend/tests/funcionamiento/`); sin APIs |
| `backend/experimentos/`         | Experimentos congelados: paquete, `tests/` y `scripts/` (validación del ground truth)          |
| `data/corpus/manifest.csv`      | Catálogo del sistema con hash y partición `dev`/`test`. Local, fuera de git                    |
| `data/experimentos/`            | Experimentos: catálogo y PDF de los 126 (`data/experimentos/corpus/`) y ground truth ([formato](backend/experimentos/GUIA_GROUND_TRUTH.md)). Local |
| `reports/experimentos/`         | Una ficha por experimento (pregunta, configuración, cifras finales, comandos)                  |
| `assets/`                       | Diseño largo, para humanos. No lo leas salvo que lo pida la spec o `specs/README.md`          |

## Gotchas
- **`pdftotext` tiene que ser el de poppler**, no el de xpdf (`pdftotext -v` lo dice). El programa busca poppler en
  todo el PATH e ignora el de xpdf (en Windows, el de Git suele estar primero). Si no lo encuentra, avisa en el log
  y usa `pdfplumber` (o `pypdf`), que da otro texto: no compares resultados entre extractores. EXP-001 se reproduce con poppler 25.07.
- **Windows:** leé y escribí archivos siempre con `encoding="utf-8"`; la consola puede no ser UTF-8.
- **`uv sync` es exacto:** sin `--all-packages` desinstala experimentos (y las reglas fallan); sin el extra,
  Docling y torch. Con GPU: `uv run --all-packages --extra cuda …`, o `uv run --no-sync …` si no hace falta sincronizar.
