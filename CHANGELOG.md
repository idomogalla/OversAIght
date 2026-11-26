# Changelog

Lo importante de cada cambio: el ground truth, el código (`.py`) y la configuración. Las cifras de cada
experimento están en su ficha de `reports/experimentos/`.

## Ground truth y corpus

- **`doc_id` del sistema con CUIT.** Un script temporal pasó los 2115 `doc_id` de `data/corpus/manifest.csv` a
  `CUIT-EMISOR-CAL-AAAAMMDD` (el CUIT es el de la columna `cuit`, igual al primer campo del nombre del PDF),
  renombró las carpetas de `artifacts/ingesta/` y el `doc_id` de su `manifest.json`, sin reconvertir.
- **Catálogo del sistema.** `data/corpus/manifest.csv` pasa a 2115 informes de 2022 a 2026 (1277 FIX, 682
  Moody's, 74 UNTREF, 57 S&P, 10 Professional Rating Services, 9 Evaluadora Latinoamericana y 6 sin detectar),
  armado con un script temporal sobre 2141 PDF. Los 126 conservan su fila y su `doc_id`; los nuevos van con
  `lote=LOTE_3`, `doc_id` `EMISOR-CAL-AAAAMMDD` (calificadora detectada en el texto con poppler) y `report_date`
  y `cuit` del nombre del archivo. `split` por emisor sobre todo el catálogo: 1798 `dev` y 317 `test` (31 de
  171 emisores); 4 de los 126 pasan a `test` en el sistema, y experimentos conserva su partición temporal. Fuera
  quedan 26: 2 `.docx` con extensión `.pdf` (Plaza Logística 2023-05-29 y Meranol 2024-04-25) y 24 repetidos por
  `sha256`, de los que queda el más viejo (resubidas, informes de grupo y archivos de Oiltanking Ebytem
  rotulados con otro emisor).
- **Corpus de experimentos en su carpeta.** El catálogo y los PDF de los 126 se copiaron a
  `data/experimentos/corpus/`, y el ground truth se movió a `data/experimentos/ground_truth/` (se movieron a mano,
  sin script). `data/corpus/` queda para el catálogo del sistema; hoy es la misma copia de los 126.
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

- **Sistema, categorías de sección de los fragmentos** (`backend/src/oversaight/secciones.py`, nuevo, y
  `base/fragmentos.py`).
  - Cada fragmento lleva una categoría de una lista cerrada de 17 (temáticas con los nombres de
    `catalog.FACTOR_CATEGORIES`, bloques del informe y texto fijo), asignada por regex sobre el título normalizado,
    primero las de la calificadora y después las comunes; sin regla, `otra`.
  - Un título falso (encabezado de página, oración, gráfico, celda, fecha, correo; o el comienzo de un encabezado o
    pie del informe, o repetido en 3 páginas o más) no abre sección: su texto sigue en la anterior.
  - Cada texto va bajo el último título de su página o de la anterior cuya franja horizontal se superpone con la
    suya: la barra lateral de la portada ya no se queda con el texto de la columna principal.
  - El descargo legal no se guarda (desde su frase de comienzo hasta el próximo título real).
  - Migración `0004_categoria.sql` (`fragmento.categoria`, con índice) y `base.leer.buscar(…, categoria=None)`:
    sin categoría saltea `metodologia_glosario` y `administrativo`.
  - Recarga de la corrida `20261126-013706-extraccion-1bfca7`: 47920 fragmentos (antes 56911); en `otra`, 2,1 % del
    texto de FIX y 0,8 % del de Moody's.

- **Sistema, base SQLite** (`backend/src/oversaight/base/`, nuevo).
  - Un archivo con tres grupos de tablas y el esquema en `migraciones/0001_registro.sql`, `0002_staging.sql` y
    `0003_texto.sql`, aplicados por `PRAGMA user_version`:
    - registro final: `emisor`, `informe`, `hecho`, `nota` y `factor`;
    - staging: `pendiente`, y `decision`, que es solo de alta (un trigger impide `UPDATE` y `DELETE`);
    - texto: `fragmento` y `fragmento_fts` (FTS5, `unicode61 remove_diacritics 2`).
  - Vistas `v_informe_vigente`, `v_hecho_vigente`, `v_nota_vigente` (con la última decisión y `conflicto`) y
    `v_historial_notas`.
  - `escribir.informe` reemplaza un informe en una transacción: lo que no es `pendiente` de un informe aprobado va
    al registro final, y lo demás a `pendiente`.
  - `claves` da la clave natural de cada dato, y `claves.contenido`, lo que dice: dos datos con la misma clave y el
    mismo contenido son uno; con otro contenido, los dos van a staging con `clave_repetida`, y una decisión sobre
    esa clave no aplica.
  - El informe queda pendiente con `sin_cuit`, `cuit_invalido` (dígito verificador), `sin_fecha`, `fecha_invalida`
    o `fecha_no_coincide` (la fecha del `doc_id`, `-AAAAMMDD` o `_AAAA-MM-DD`, contra la impresa).
  - `fragmentos.armar` arma un fragmento por sección.
  - `leer.hechos` y `leer.buscar` leen por emisor y fecha de corte, sobre la conexión de solo lectura.
  - `rutas.base()` y `rutas.cuit(doc_id)`.
  - `oversaight extraer` suma la etapa `base`, y el comando nuevo `oversaight cargar --run <run_id>` recarga una
    corrida.
- **Experimentos, rutas de datos.** Por defecto, `rutas.carpeta_pdf()`, `DEFAULTS["manifest"]` de la CLI,
  `rutas_evaluacion`, los scripts y el `conftest` de sus tests apuntan a `data/experimentos/`.
- **Sistema, progreso de la corrida.** `Corrida.documento` registra la etapa `documento` con `posicion` y
  `total`, y el log la muestra como «(i/N)»; la usan `oversaight ingestar` y `oversaight extraer`.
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
- **Carpetas por dueño.** Experimentos lee su configuración de `config/experimentos/` y sus artefactos de
  `artifacts/experimentos/ingesta/` (`rutas.CONFIG`, `rutas.carpeta_artefactos()`, más las ayudas y los mensajes
  que las nombran). El sistema deja cada artefacto en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/`
  (`ingesta.carpeta(doc_id, config_hash)`). Acepta solo un `doc_id` con letras, dígitos y `-` o `_` entre ellos, que no sea un nombre reservado de
  Windows: es la misma carpeta en Windows y en Linux, y no se sale de ahí. `documento.leer`
  solo acepta carpetas de ese nivel. Si el PDF de un `doc_id` cambia, se reconvierte en la misma carpeta.
- **Paquete del sistema: reglas sobre Docling.** Contrato propio, versión 0.1 (`schema.py`, los mismos campos y
  reglas que v0.3); `catalog.py` (métricas con nombre estándar y alias comunes, reconocidos por clave canónica,
  exacta o parcial; categorías de factores); `numbers.py` (números, meses, números por celda; también lee «−»);
  `perfiles.py` y `escalas.py` (perfiles y escalas validados con Pydantic al cargar). `extraccion/`: ubicar la
  variante y las tablas, leer celdas por el período de su columna (no por posición: tablas de 1 o 2 períodos,
  filas de período que se juntan, mes de cierre del contexto, escala a mitad de tabla), notas en celdas y en ítems
  del mismo bloque (perspectiva pegada, tabla de anteriores, acción solo junto a su nota), emisor, fecha y tipo
  en la primera página, y construir cada registro en el contrato. Lo que no pasa queda pendiente con su error, y
  lo no encontrado, `null` con su fragmento. CLI `oversaight extraer --doc <doc_id> | --all`, con salida en
  `runs/<run_id>/predictions/`, `reglas/` y `meta.json`. `documento.py` suma el orden de lectura de ítems y tablas
  y el `bbox` de cada celda; `Corrida.etapa` deja que la etapa sume datos al evento de fin. Tests de las reglas
  (`unitarios/test_reglas.py`) y de punta a punta (`funcionamiento/test_extraer.py`); los informes falsos suman
  calificadora, emisor y fecha al final, y `fix_con_tabla` arma un FIX con una tabla a medida.
- **Reglas: período y fecha.** `extraccion/tablas.py` toma el mes de cierre también de las filas de la tabla, y
  el fin de un año móvil sin fin, de la columna interina más cercana. El perfil puede declarar `ejercicio`: un
  encabezado entero que por convención es un ejercicio de 12 meses (la celda queda con
  `periodo_por_convencion`). `moodys_con_tabla` arma un Moody's con una tabla a medida.
- **Contrato del sistema 0.2: todo entra.** `MetricObservation` suma `period_raw` (el encabezado como figura) y
  deja opcionales `period_end`, `period_months` y `period_type`; ya no rechaza un monto sin escala ni un año
  móvil que no dura 12 meses. `RatingObservation` deja opcionales `instrument` e `instrument_type`, y
  `ReportInfo`, `issuer_name`, y suma `revision`. `extraccion/construir.py` arma siempre el dato y calcula sus
  señales (`revision.estado = "pendiente"` y `revision.senales`). Lectura de período: «nT AAAA» son 3n meses, y
  más de 12 meses no cuenta como duración.
- **`observaciones.csv` en cada corrida de `extraer`.** `extraccion/salida.py` escribe, informe por informe, una
  fila por valor con las columnas del ground truth de experimentos más `periodo_original`, `estado_revision` y
  `senales`.
- **Reglas: lo que corrigió la revisión.** El mes de cierre del ejercicio completa solo un período de 12 meses
  que no es año móvil (un interino sin mes ya no termina en diciembre); la convención `ejercicio` exige que el
  encabezado traiga un mes («Proy. 2025» no entra); un año móvil entre dos interinas a igual distancia toma el
  fin de la más reciente; `periodo_reconocido` describe la lectura, antes de la convención.

## Configuración y entorno

- `config/sistema/secciones.yaml` (nuevo): las categorías de sección con su descripción y, por calificadora y en
  común, las regex de títulos falsos, de prefijos que se quitan, de comienzo del descargo legal y de cada categoría.

- `OVERSAIGHT_BASE`: el archivo SQLite del sistema (por defecto `artifacts/base/oversaight.sqlite`, fuera de git).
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
- `config/docling.yaml`, `config/escalas.yaml`, `config/precios.yaml` y `config/perfiles/` pasan sin cambios a
  `config/experimentos/`: el `config_hash` de Docling sigue siendo `41803b8a…`. Los 126 artefactos de
  experimentos pasan a `artifacts/experimentos/ingesta/`, una carpeta local. Los del sistema, de
  `artifacts/sistema/ingesta/`, ya no estaban y se reconvierten bajo demanda, sin script de mudanza. Los
  comentarios de `config/sistema/docling.yaml` y `config/experimentos/escalas.yaml` nombran las rutas nuevas.
  `test_docs.py` comprueba que ningún documento ni ficha nombre una ruta movida.
- `pyproject.toml` de la raíz: dependencias del sistema (`docling-core`, `pyyaml`, `typer`), extras `cpu`/`cuda`
  con Docling, script `oversaight`, sources e índices de torch y cuatro conflictos entre los extras de los dos
  paquetes. El lock no cambia versiones.
- `Dockerfile` (`prod`): Docling en CPU con sus modelos (layout, TableFormer, RapidOCR en español) y corrida sin
  red; `CMD oversaight --help`.
- `config/sistema/perfiles/` (FIX, Moody's Local y UNTREF) con las variantes de diseño y todas las regex de las
  reglas, y `config/sistema/escalas.yaml`, copia de las versiones de experimentos sin el campo `objeto`. El
  sistema declara `pydantic>=2.12,<3`, que antes llegaba solo por `docling-core`; el lock reordenó marcadores.
- El sistema trabaja solo con FIX y Moody's Local: sale `config/sistema/perfiles/UNTREF_ACR_UP.yaml` y las escalas
  `UNTREF_ACR_UP_BS` y `UNTREF_ACR_UP_BV` de `config/sistema/escalas.yaml`. Un informe de otra calificadora sale
  con `extraction: null`.
- Perfiles del sistema, ajustados con `dev` del catálogo grande: la fecha de FIX se lee también sin «de» entre día
  y mes (el pie «7 diciembre 2022»), y Moody's declara `ejercicio` (un encabezado que es solo mes y año,
  «Jun-2024», es un ejercicio de 12 meses; «Dic-2024 Irregular» no). Moody's lee el trimestre «2T 2022» y FIX,
  «meses 9» (el número después de «meses»).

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
