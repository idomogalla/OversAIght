# Changelog

Lo importante de cada cambio: el ground truth, el código (`.py`) y la configuración. Las cifras de cada
experimento están en su ficha de `reports/experimentos/`.

## Ground truth y corpus

- **Corpus.** `data/corpus/manifest.csv` tiene 126 informes (81 FIX, 39 Moody's Local, 6 UNTREF) con hash,
  `lote`, `paginas`, `capa_texto` y una partición temporal en `split`: `dev` hasta 2025 (107) y `test` en 2026
  (19). `agency` usa solo códigos (`FIX_SCR`, `MOODYS_LOCAL_AR`, `UNTREF_ACR_UP`).
- **Formato.** El ground truth son cinco tablas CSV editables en `data/ground_truth/` (`gt_informes.csv`,
  `gt_observaciones.csv`, `gt_ratings.csv`, `gt_factores.csv`, `gt_eventos.csv`), una fila por dato; las notas y
  los factores llevan página y cita, y las observaciones, página. Son la única fuente del evaluador. Los JSON por
  informe y `review_log.csv` salen del repositorio junto con `data/`: la auditoría de los 9 JSON piloto (estado
  `reviewed`, cita completa del factor de baja en los cuatro Mercado Pago y los minutos de revisión) queda en el
  historial de `main` y, en local, en esos archivos. Las siete tablas intermedias se borraron.
- **Alcance.** `gt_informes.csv` suma `alcance_metricas`, `alcance_ratings` (`objeto` u `objeto:ambito_moneda`) y
  `alcance_factores`: qué anota cada informe. Todos tienen `*` en `alcance_ratings`; en `alcance_metricas`,
  todos salvo los 6 UNTREF y `ALUAR-FIX-20221005` (sin tabla financiera); en `alcance_factores`, todos salvo
  UNTREF.
- **Contenido.** 126 informes (124 `reviewed`, 2 `adjudicated`), 8.373 observaciones, 619 notas, 896 factores y
  84 eventos clave. Todo se transcribió y cotejó contra los PDF.
  - Correcciones de escala, período, valor y nota donde el PDF lo permitía; cada decisión queda en
    `comparabilidad` o `notas` del informe.
  - Las celdas `NA`, `-` y `--` se anotan como ausentes. Queda sin anotar una celda con inconsistencias en el
    anexo: el EBITDA semestral de `ARCOR-FIX-20221005`.
  - Los encabezados de período de Camuzzi y Mercado Pago (`periodo_original`) son los impresos en el PDF.
  - Las ON de Mercado Pago toman el ámbito de moneda del «Resumen» y del Anexo II.
  - `gt_eventos.csv` pasa de 5 a 84 eventos (notas, perspectivas, saltos de ratios y caídas de EBITDA) entre
    informes consecutivos del mismo emisor y calificadora.
  - Se retiró `filas_no_convertidas.csv`: sus siete filas se resolvieron contra el PDF.

## Código

- **`schema.py`.** Contrato v0.3: `rating_watch` separado de `outlook`; en la evidencia, `bloque_ref` de Docling
  y `bbox`; en las métricas, `anualizado` y `value` normalizado (Decimal) junto a `value_raw`; `revision` y
  `metodo_extraccion` opcionales; agencia `UNTREF ACR UP`. Las entradas v0.2 se normalizan al cargar.
- **`rutas.py`** (nuevo). Rutas del repo: `RAIZ`, `CONFIG`, `carpeta_pdf()` (`OVERSAIGHT_DATA_DIR`),
  `carpeta_corridas()` (`OVERSAIGHT_RUNS_DIR`) y `carpeta_artefactos()`.
- **`runlog.py`** (nuevo). Registro de corridas en `runs/runs.jsonl` y un log por corrida.
- **`ratings.py`.** Lee las escalas de `config/escalas.yaml`, con vigencias; suma las de UNTREF y el corto plazo
  de FIX y Moody's. `notch_change` recibe las fechas de los dos informes y una lista opcional donde
  anota por qué una comparación no se pudo hacer.
- **`perfiles.py`** (nuevo). Detecta la calificadora y carga su perfil de `config/perfiles/`.
- **`catalog.py`.** 14 métricas (suma `cfo_deuda`), cada una con `sentido`, y alias por agencia.
- **`numbers.py`.** `parse_value` marca como ambiguos los literales fuera de la convención argentina y deja su
  valor en `null`; `valores_posibles` devuelve las lecturas posibles de un literal.
- **`validation.py`.** `evidence_unverifiable` para una página sin texto verificable: el router la manda a
  revisión, también en modo autónomo.
- **`agent.py`, `alerts.py`, `store.py`.** `rating_watch` y `value` normalizado en el historial SQLite
  (`rating_watch` se agrega al abrir una base anterior), las alertas y la validación. La fecha del informe llega a la
  validación de notas y a `notch_change`.
- **`prompts.py`.** Pide `rating_watch` aparte de la perspectiva y no completar `value`; versiones `agent-0.2.1`,
  `zeroshot-0.2.1` y `zeroshot-pdf-0.1.1`.
- **`ingesta.py`** (nuevo). Convierte cada PDF con Docling a `artifacts/ingesta/<doc_id>/`: texto por página,
  `docling.json`, ítems, tablas y `manifest.json`. OCR automático por umbral, reutilización por `sha256`,
  `config_hash` y `VERSION_INGESTA` (4), estados `OK`, `ERROR` e `INTERRUMPIDO`, y unión de las tablas partidas
  entre páginas (`tables/`, `tables_index.json`; si la unión falla, `UNION_FALLIDA` y tablas sin unir).
- **`parsing.py`.** Usa solo el `pdftotext` de poppler e ignora el de xpdf; sin poppler, `pdfplumber` o `pypdf`
  con un WARNING, y `backend="pdftotext"` falla. Backend `docling`: lee los artefactos de la ingesta por el
  `sha256` del PDF, con tablas (`TablaParseada`, `CeldaParseada`), ítems con `bbox` y `config_hash`.
- **`baselines/deterministic.py`.** Usa los perfiles. Con `docling` (B2b) corre las mismas reglas sobre un texto
  con layout dibujado desde los ítems y las tablas unidas de la ingesta.
- **`llm.py`.** Costo por etapa: el que informa la API (`usage.cost` de OpenRouter) o, si no viene, el calculado
  con `config/precios.yaml`; registra `reasoning_tokens` y `cache_write_tokens`.
- **`pipeline.py`.** `ingest` recibe el parser; `PipelineResult` registra `parser` y `config_hash`.
- **`evaluation/dataset.py`.** Solo lee los cinco CSV y arma `ReportExtraction` en memoria; cada error dice
  archivo y línea. Lee el alcance y rechaza una fila fuera del alcance de su informe.
- **`evaluation/matching.py`, `evaluation/score.py`.** Solo puntúan dentro del alcance; lo de afuera suma
  `no_evaluadas`. `score` verifica las citas con el parser del `meta.json` de cada corrida, con caché por
  `(parser, doc_id)`, y el reporte suma las filas «Parser», «No evaluados» e «Informes con factores anotados».
- **`evaluation/run.py`.** Registra el parser efectivo y el `config_hash` en `meta.json` y en cada predicción;
  `--resume` con otro parser falla con `ParserDistinto`; un informe que falla en `deterministic` queda con
  `error` y la corrida sigue.
- **`evaluation/e1_ingesta.py`** (nuevo). Evaluación E1: qué recupera la ingesta contra el ground truth.
- **`cli.py`.** Typer, con los mismos subcomandos: `ingest`, `parsear`, `predict`, `score` y `eval-ingesta`.
  `--parser pdftotext|docling` en `predict` e `ingest`; nombre de carpeta por defecto
  `<sistema>[_<modelo>][_<parser>][_s<n>]`; `predict` deja un log por corrida y `parsear` devuelve 1 si algún
  documento quedó en `ERROR`.
- **`backend/scripts/`.** `validar_gt_csv.py` (nuevo) valida los CSV sin escribir;
  `compare_manual_annotation.py` lee el ground truth de los CSV. Se borraron los importadores de un solo uso.
- **Tests.** Reglas del repo (`test_repo_rules.py`: capas, imports, ground truth, archivos versionados,
  dependencias con versión) y documentación (`test_docs.py`: rutas y subcomandos que nombran los `.md`, tope de
  la memoria). Un archivo de tests por módulo nuevo o cambiado (escalas, perfiles, valor normalizado, ingesta
  con un `DoclingDocument` armado a mano, B2b, CLI, alcance, lectura de los CSV, E1); los de Docling real
  son `slow`, y los que necesitan los PDF del corpus se saltean si no están.

- **Experimentos congelados y paquete del sistema.** El paquete que produjo EXP-001 a EXP-003 pasó, sin cambiar la
  lógica, a `backend/experimentos/` como `oversaight_experimentos` (CLI `oversaight-exp`), con sus tests y scripts.
  Cambió solo lo que nombra el paquete, la CLI o las rutas: imports, logger, profundidad de `RAIZ`/`ROOT` y la
  línea de `eval-ingesta` que cita la ruta de sus definiciones. `backend/src/oversaight/` nace vacío, con
  `ruff.toml` propio (complejidad, bandit, nombres, sin `print` ni código comentado).
- **Reglas del repo.** `backend/tests/` queda con `test_repo_rules.py` y `test_docs.py`, que cubren los dos
  paquetes: las reglas son funciones sobre una carpeta, probadas con archivos malos y buenos. Para el sistema,
  además: 250 líneas por archivo, 40 por función, docstrings, sin `except: pass`, `TODO`, `type: ignore` sin motivo
  ni cita fija, e imports cruzados prohibidos en los dos sentidos. `test_docs.py` comprueba `oversaight-exp X`.
- **Paquete del sistema: ingesta con Docling** (`backend/src/oversaight/`). `rutas.py` (carpetas, catálogo y
  verificación de rutas de entrada), `registro.py` (`runs/<run_id>/eventos.jsonl` y `resumen.json`), `ingesta/`
  (conversión en CPU, CUDA o MPS con OCR de zonas si una página queda sin texto; unión de tablas partidas;
  artefacto en `artifacts/sistema/ingesta/<sha256>-<config_hash>/` con `docling.json`, `imagenes/`,
  `documento.md`, `tablas/*.csv` y `manifest.json`), `documento.py` (ítems y tablas con página, `bloque_ref`,
  `bbox` y capa) y la CLI `oversaight ingestar --doc <doc_id> | --all [--force]`. Tests en
  `backend/tests/unitarios/` y `backend/tests/funcionamiento/`, con informes falsos en
  `backend/tests/documentos_falsos.py`; `test_docs.py` comprueba los comandos `oversaight` documentados.

## Configuración y entorno

- `config/escalas.yaml` (escalas de calificación con vigencia y fuente), `config/perfiles/` (FIX, Moody's Local,
  UNTREF y genérico), `config/docling.yaml` (configuración de la ingesta) y `config/precios.yaml` (precios por
  modelo, reemplaza a `pricing.json`).
- Un solo `pyproject.toml` y `uv.lock`, en la raíz; Python 3.13; código en `backend/` (`src/`, `tests/`,
  `scripts/`); `ruff` con `line-length = 110`; dependencias con cota de versión.
- Docling y torch se instalan con los extras `cpu` o `cuda`, que se excluyen entre sí.
- El paquete pasa a la versión 0.3.0, a la par del contrato. El `Dockerfile` y la CI usan uv 0.13.9.
- `Dockerfile` de producción: `python:3.13-slim-trixie` con poppler 25.03, Docling y sus modelos descargados en el
  build; `parsear` corre sin red. No lleva tests, Git ni `data/`.
- CI en Ubuntu: lint y tests rápidos, sin secretos ni llamadas a modelos.
- Se eliminó el `Makefile`: todo se corre con `uv run oversaight`.
- `.gitignore` de Python. Fuera de git: `data/` entera, PDF, `runs/`, `artifacts/`, bases SQLite, `.env` y todo
  `reports/` salvo el `README.md` de cada ficha.

- **Workspace de uv.** La raíz es el proyecto `oversaight` (0.1.0, sin dependencias) y el workspace; el miembro
  `backend/experimentos/` (`oversaight-experimentos` 0.3.0) declara las dependencias de hoy y los extras
  `cpu`/`cuda` con sus índices de torch; el conflicto entre extras está en la raíz. Todo `uv sync` lleva
  `--all-packages`. `uv.lock` regenerado sin cambiar versiones.
- **Docker y CI.** `backend/experimentos/Dockerfile` (con su `Dockerfile.dockerignore`) es la imagen de hoy, que
  reproduce las fichas, con CMD `oversaight-exp --help`. El `Dockerfile` de la raíz es nuevo: `prod` instala solo
  `oversaight` y comprueba que se importa; `dev` suma el grupo dev. El CI comprueba el lock, sincroniza
  `--all-packages` y corre las reglas y los tests de experimentos en pasos separados.
- `config/sistema/docling.yaml`: configuración de Docling del sistema (umbral de caracteres por página para el
  OCR, imágenes de figuras, `device: auto`); `config/docling.yaml` sigue siendo de experimentos.
- `pyproject.toml` de la raíz: dependencias del sistema (`docling-core`, `pyyaml`, `typer`), extras `cpu`/`cuda`
  con Docling, script `oversaight`, sources e índices de torch y cuatro conflictos entre los extras de los dos
  paquetes. El lock no cambia versiones.
- `Dockerfile` (`prod`): Docling en CPU con sus modelos (layout, TableFormer, RapidOCR en español) y corrida sin
  red; `CMD oversaight --help`.

## Repositorio

- Un solo pipeline, el paquete `oversaight-agent`. Se retiraron el MVP de `workflow/`, una app web previa y
  su API.
- `AGENTS.md` (mapa y reglas del repo), `CLAUDE.md`, `SPECS.md` (qué hace el programa hoy), `ARCHITECTURE.md`
  (módulos por capas), `docs/memoria.md` (fallos y dudas, con tope) y `specs/README.md` (formato de spec).
- `README.md` con instalación, proveedores (OpenAI, OpenRouter, Gemini, Ollama), cómo definir la clave y Docker.
- La arquitectura de `assets/` iteración 1 vuelve a ser el documento original del 29 de octubre de 2026. La distancia al programa está en `DISTANCIA.md`.
- La documentación (`AGENTS.md`, `ARCHITECTURE.md`, `SPECS.md`, los README, la guía de ground truth, las fichas
  y el documento de iteración 2) nombra las rutas y la CLI nuevas. `ARCHITECTURE.md` separa las tablas de capas
  por paquete y suma las reglas del paquete nuevo.
