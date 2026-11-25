# Especificación del pipeline

El programa que corre es el de experimentos: el paquete `oversaight-experimentos` (`backend/experimentos/`), congelado. Esta especificación describe lo que hace hoy; el paquete del sistema (`backend/src/oversaight/`) suma su parte a medida que la construye (hoy, la ingesta: sección «Sistema»). El diseño más largo está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`. La propuesta inicial, del 29 de octubre de 2026, está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`. La distancia entre las dos está en `DISTANCIA.md`. Si se contradicen, manda el código y esta ficha.

## Recorrido

```
PDF → parseo (parse_pdf: pdftotext de poppler, o los artefactos de Docling con --parser docling)
    → agente con herramientas → validación → router → SQLite → alertas determinísticas
```

`parse_pdf` (`parsing.py`) usa solo el `pdftotext` de poppler e ignora el de xpdf. Sin poppler, usa `pdfplumber` o
`pypdf` con un WARNING, y `--parser pdftotext` falla. Con `--parser docling` no convierte nada: lee los artefactos
que dejó la ingesta.

La ingesta con Docling (`oversaight-exp parsear --all` o `--doc <doc_id>`) deja `artifacts/ingesta/<doc_id>/` con el
texto de cada página sin unir, para que cada cita quede en su página, y las tablas que Docling parte entre páginas
ya unidas. Un documento se reutiliza si su manifest está al día (mismo `sha256`, `config_hash` y
`version_ingesta`), salvo `--force`.

En `ingest`, reingestar el mismo PDF, mismo hash, no lo reprocesa salvo `--force`. La autonomía está en la
extracción. Validar, rutear y alertar es Python.

El comando es `oversaight-exp`, con los subcomandos `ingest`, `parsear`, `predict`, `score` y `eval-ingesta`.
`predict` e `ingest` aceptan `--parser pdftotext|docling`; `predict --system deterministic --parser docling` corre
B2b.

## Contrato v0.3

`ReportExtraction` en `backend/experimentos/src/oversaight_experimentos/schema.py`. `schema_version` es `"0.3"`; las entradas v0.2 se cargan sin cambios en los archivos y se normalizan a v0.3 al cargar y serializar. Lo producen el agente, B1, B1.5 y B2, y es el objeto del ground truth.

| Parte | Qué guarda |
|---|---|
| `report` | Razón social, agencia (`FIX SCR`, `Moody's Local AR`, `UNTREF ACR UP`, `Otra`), fecha `YYYY-MM-DD`, tipo de informe |
| `ratings` | Instrumento, tipo, nota literal, perspectiva, acción, nota anterior si este informe la dice |
| `ratings[].rating_watch` | Revisión especial, distinta de `outlook`: `positiva`, `negativa`, `en_desarrollo` o `null` (predeterminado). Compatible con entradas sin el campo |
| `metrics` | Un id del catálogo, el rótulo original, el valor literal, período `YYYY-MM`, duración y tipo (`fiscal_year`, `interim`, `ltm`) |
| `factors` | Driver o disparador de suba o de baja, categoría, polaridad y una síntesis |
| evidencia | En cada uno: página y cita literal de esa página |
| `evidence[].bloque_ref` | `self_ref` original de Docling, con el prefijo «#/»; nunca inventado. Predeterminado: `null` |
| `evidence[].bbox` | Cuatro coordenadas del bloque en el documento de origen. Predeterminado: `null` |
| `metrics[].anualizado` | Si el valor está anualizado (`true`/`false`); `null` si no se conoce, también por defecto |
| `metrics[].value` | Decimal normalizado (serializado como texto), calculado por Python. Un valor distinto de la lectura automática exige revisión `confirmado` o `corregido`; `null` si sigue sin resolver. `value_raw` conserva el literal |
| `revision` | Opcional en ratings, métricas y factores; predeterminado `null`. No impone transiciones ni calcula señales |
| `revision.estado` | `automatico` (predeterminado), `pendiente`, `corregido` o `confirmado` |
| `revision.senales` | Lista de señales; predeterminado: lista vacía independiente |
| `revision.revisor` | Identificación del revisor; predeterminado: `null` |
| `revision.revisado_en` | Fecha y hora validadas, serializadas en ISO 8601; predeterminado: `null` |
| `metodo_extraccion` | En ratings, métricas y factores: `regla`, `llm` o `humano`; predeterminado `null` si se desconoce, incluidos los datos antiguos |

El modelo transcribe `value_raw`. Python calcula el número. Un monto exige escala (`miles`, `millones`, …). Un porcentaje o un múltiplo no lleva escala. Un año móvil dura 12 meses.

Todas las métricas, extraídas o anotadas, tienen `value_raw` y `value`: el primero permite auditar la
transcripción y el segundo se persiste y se usa en evaluación numérica, historial y alertas. El esquema
para el LLM omite `value`; no se le pide normalizar. Los JSON anteriores calculan el campo al cargar.
La revisión puede resolver errores tipográficos del literal sin modificarlo. `numbers.py` sigue marcando como
ambiguos los formatos no seguros; sin revisión, su `value` queda `null` y se deriva a revisión humana.
La evaluación mide por separado exactitud literal (`value_raw`) y numérica (`value`).

Una página sin texto verificable produce `evidence_unverifiable`: requiere OCR o revisión visual y
no se aprueba automáticamente. Una cita ausente en una página con texto sigue siendo un error.

El catálogo tiene 14 métricas en `catalog.py`, con alias distintos para FIX y para Moody's. El modelo elige un id o no reporta la fila. No inventa conceptos. Dos agencias pueden usar el mismo id con definiciones que no se comparan entre sí (`agency_specific`).

Cada métrica y cada factor dice si fue `extracted`, `derived` o `inferred`.

## Validación y router

`validation.py` emite errores y advertencias. El modelo no se aprueba solo. `router.py` asigna `approved`, `pending_review` o `blocked`.

Bloquean, entre otros, una cita que no aparece en el documento (`quote_not_found`; si aparece en otra página, `quote_wrong_page` es un error que va a revisión), un valor que no aparece, una página fuera de rango y una escala de nota desconocida. `value_wrong_column` es un error: el valor está bajo otro encabezado de período. `label_not_alias` es una advertencia: el rótulo no es un alias del catálogo para esa agencia. En modo `supervised`, un error o una advertencia manda la celda a revisión humana.

## Alertas

`alerts.py` compara el informe nuevo con el anterior del mismo emisor y agencia. El modelo no decide si hay alerta.

Cubre cambio de nota (notches), cambio de perspectiva, retiro, umbral de un ratio, variación de un indicador comparable y reexpresión o discrepancia del mismo período. Las variaciones de montos en pesos se calculan dentro de un mismo informe. Entre informes se comparan ratios; los montos, solo para detectar la reexpresión de un mismo período.

## Baselines

Sirven para medir el agente. Llenan el mismo contrato.

| Sistema | Módulo | Qué hace |
|---|---|---|
| B2 `deterministic` | `baselines/deterministic.py` | Reglas sobre la tabla en ARS y regex de calificaciones. Sin modelo. No extrae factores. Con `--parser docling` (B2b) corre las mismas reglas sobre un texto con layout dibujado desde los ítems y las tablas unidas de la ingesta |
| B1 `zero_shot` | `baselines/zero_shot.py` | Un prompt sobre el texto parseado. Sin herramientas ni validación |
| B1.5 `zero_shot_pdf` | `baselines/zero_shot.py` | El mismo prompt, con el PDF adjunto y sin parser |
| Agente | `agent.py`, `pipeline.py` | Tool calling, validación con reintento, historial y alertas |

## Evaluación

`data/corpus/manifest.csv` fija los informes y la partición, en la columna `split`. La partición es temporal:
`dev` son los informes hasta 2025 (107) y `test` los de 2026 (19). Todos los sistemas procesan el corpus en orden
cronológico; `--split dev|test|all` elige qué se puntúa.

Cada corrida de `predict` registra el parser efectivo (`parser`) en `runs/<corrida>/meta.json` y en cada
predicción y, con `docling`, el `config_hash` de la ingesta; `zero_shot_pdf` queda con `parser: null`. Sin
`--run-name`, la carpeta se llama `<sistema>[_<modelo>][_<parser>][_s<n>]`: el `/` y el `:` del modelo pasan a
`-`, y el parser no va en `zero_shot_pdf`. `--resume` sobre una carpeta con predicciones de otro parser, o sin
`parser`, falla con `ParserDistinto` sin procesar nada.

El ground truth está en cinco tablas CSV de `data/ground_truth/`, con columnas en español: una fila por dato,
con su página y su cita. Se editan a mano y son la única fuente del evaluador, que arma `ReportExtraction`
en memoria. La guía de formato y de anotación, con las cifras del ground truth, es `backend/experimentos/GUIA_GROUND_TRUTH.md`.
`load_ground_truth` rechaza, con `archivo:línea`, una fila fuera del alcance de su informe.

`evaluation/score.py` calcula precisión, recall y F1, con intervalo bootstrap por documento, para métricas,
calificaciones y factores, más alertas, tokens, llamadas, costo y latencia por informe. El costo es el que informa
la API y, si no viene, el que sale de `config/precios.yaml`. Las citas se verifican con el parser de cada corrida
(el de `runs/<corrida>/meta.json`; sin el campo, el de `parse_pdf`), con caché por `(parser, doc_id)`, y el
reporte suma la fila «Parser». Sin poppler, una corrida con `parser: pdftotext` falla en vez de cambiar de backend.

Solo se puntúa lo que el ground truth anota en cada informe, según `data/ground_truth/gt_informes.csv`:
`alcance_metricas`, `alcance_ratings` (`objeto` u `objeto:ambito_moneda`) y `alcance_factores`. Lo demás se cuenta
como «no evaluado» y el reporte lo muestra por grupo. Dentro del alcance, un período o una nota de más es un error. Los factores de un
informe sin alcance de factores no suman TP, FP ni FN.

`oversaight-exp eval-ingesta` (E1) mide contra el ground truth qué recupera la ingesta con Docling, sin red ni LLM, y
escribe su reporte y sus tablas en `reports/`.

## Sistema: ingesta con Docling

El paquete del sistema (`backend/src/oversaight/`) tiene su propia entrada, sin nada de experimentos:

```
oversaight ingestar --doc <doc_id> | --all [--force]
    → hash del PDF y de config/sistema/docling.yaml (con la versión de ingesta)
    → artefacto al día: se reutiliza (evento «saltado») | si no: Docling convierte
    → artifacts/sistema/ingesta/<sha256[:16]>-<config_hash[:12]>/
    → documento.leer(carpeta): ítems y tablas con su procedencia
```

- **Reutilización:** la carpeta se nombra por el hash del PDF y el de la configuración, así que otra
  configuración u otra versión nunca leen un artefacto ajeno. Se reutiliza si el manifest coincide en los dos
  hashes completos, salvo `--force`.
- **Conversión:** `device: auto` usa CUDA, MPS o CPU. La primera pasada va sin OCR; si alguna página queda bajo
  `umbral_caracteres_pagina`, se reconvierte con el OCR de zonas de Docling (`paginas_ocr` dice qué páginas lo
  dispararon).
- **Artefacto:** el `DoclingDocument` sin modificar, las figuras, un markdown por página (con encabezados y pies),
  un CSV por tabla unida y el manifest, que se escribe al final. Las tablas que Docling parte entre páginas
  (página siguiente, mismo ancho, sin fila de períodos) se unen al leer, según los grupos del manifest.
- **Lectura:** `documento.leer` devuelve cada ítem con texto, etiqueta, página, `bloque_ref`, `bbox` y capa
  (`body` o `furniture`), y cada tabla con su grilla, la página de cada fila y el `bbox` de cada fragmento.
- **Registro:** cada corrida deja `runs/<run_id>/eventos.jsonl` (etapas `hash`, `conversion` y `escritura`; un
  error trae tipo, mensaje y traceback) y `runs/<run_id>/resumen.json`. Un PDF que falla no frena a los demás, y
  el comando sale con 1.

## Fuera de este programa

No hay interfaz web ni API HTTP. El historial es SQLite, no PostgreSQL. Los PDF no se versionan.
