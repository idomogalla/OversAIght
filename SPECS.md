# Especificación del pipeline

El programa que corre es el paquete `oversaight-agent`. Esta especificación describe lo que hace hoy. El diseño más largo está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`. Si se contradicen, manda el código y esta ficha.

## Recorrido

```
PDF → parseo (pdftotext -layout) → agente con herramientas
    → validación → router → SQLite → alertas determinísticas
```

Reingestar el mismo PDF, mismo hash, no lo reprocesa salvo `force`. La autonomía está en la extracción. Validar, rutear y alertar es Python.

El comando es `oversaight` (`make ingest`, `make agent`, `make b1`, `make b15`, `make b2`, `make eval`).

## Contrato v0.3

`ReportExtraction` en `backend/src/oversaight_agent/schema.py`. `schema_version` es `"0.3"`; las entradas v0.2 se cargan sin cambios en los archivos y se normalizan a v0.3 al cargar y serializar. Lo producen el agente, B1, B1.5 y B2, y es el objeto del ground truth.

| Parte | Qué guarda |
|---|---|
| `report` | Razón social, agencia (`FIX SCR`, `Moody's Local AR`, `UNTREF ACR UP`, `Otra`), fecha `YYYY-MM-DD`, tipo de informe |
| `ratings` | Instrumento, tipo, nota literal, perspectiva, acción, nota anterior si este informe la dice |
| `ratings[].rating_watch` | Revisión especial, distinta de `outlook`: `positiva`, `negativa`, `en_desarrollo` o `null` (predeterminado). Compatible con entradas sin el campo |
| `metrics` | Un id del catálogo, el rótulo original, el valor literal, período `YYYY-MM`, duración y tipo (`fiscal_year`, `interim`, `ltm`) |
| `factors` | Driver o disparador de suba o de baja, categoría, polaridad y una síntesis |
| evidencia | En cada uno: página y cita literal de esa página |
| `evidence[].bloque_ref` | `self_ref` original de Docling, con prefijo `#/`; nunca inventado. Predeterminado: `null` |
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

Todas las extracciones y anotaciones comparten `value_raw` y `value`: el primero permite auditar la
transcripción y el segundo se persiste y se usa en evaluación numérica, historial y alertas. El esquema
para el LLM omite `value`; no se le pide normalizar. Los JSON anteriores calculan el campo al cargar.
La revisión puede resolver errores tipográficos del literal sin modificarlo. B09 sigue marcando como
ambiguos los formatos no seguros; sin revisión, su `value` queda `null` y se deriva a revisión humana.
La evaluación mide por separado exactitud literal (`value_raw`) y numérica (`value`).

Una página sin texto verificable produce `evidence_unverifiable`: requiere OCR o revisión visual y
no se aprueba automáticamente. Una cita ausente en una página con texto sigue siendo un error.

El catálogo tiene 13 métricas en `catalog.py`, con alias distintos para FIX y para Moody's. El modelo elige un id o no reporta la fila. No inventa conceptos. Dos agencias pueden usar el mismo id con definiciones que no se comparan entre sí (`agency_specific`).

Cada dato dice si fue `extracted`, `derived` o `inferred`.

## Validación y router

`validation.py` emite errores y advertencias. El modelo no se aprueba solo. `router.py` asigna `approved`, `pending_review` o `blocked`.

Bloquean, entre otros, una cita que no está en la página, un valor que no aparece, una página fuera de rango y una escala de nota desconocida. `value_wrong_column` es un error: el valor está bajo otro encabezado de período. `label_not_alias` es una advertencia: el rótulo no es un alias del catálogo para esa agencia. En modo `supervised`, un error o una advertencia manda la celda a revisión humana.

## Alertas

`alerts.py` compara el informe nuevo con el anterior del mismo emisor y agencia. El modelo no decide si hay alerta.

Cubre cambio de nota (notches), cambio de perspectiva, retiro, umbral de un ratio, variación de un indicador comparable y reexpresión o discrepancia del mismo período. Los montos en pesos no se comparan entre informes. Entre informes se comparan ratios.

## Baselines

Sirven para medir el agente. Llenan el mismo contrato.

| Sistema | Módulo | Qué hace |
|---|---|---|
| B2 `deterministic` | `baselines/deterministic.py` | Reglas sobre la tabla en ARS y regex de calificaciones. Sin modelo. No extrae factores |
| B1 `zero_shot` | `baselines/zero_shot.py` | Un prompt sobre el texto parseado. Sin herramientas ni validación |
| B1.5 `zero_shot_pdf` | `baselines/zero_shot.py` | El mismo prompt, con el PDF adjunto y sin parser |
| Agente | `agent.py`, `pipeline.py` | Tool calling, validación con reintento, historial y alertas |

## Evaluación

`data/corpus/manifest.csv` fija los informes y la partición. `dev` es el primer informe de cada emisor. `test` es el resto. Todos se procesan en orden cronológico. Se puntúa la partición elegida.

El ground truth está en las siete tablas CSV de `data/ground_truth/`, con columnas en español,
identificadores estables y evidencias relacionadas. Es la única fuente activa del evaluador, que
reconstruye `ReportExtraction` en memoria; no se generan ni leen JSON por documento.
El estado de partida es `prefilled_needs_review` y las filas importadas verificadas conservan
su revisión. La guía de formato es `backend/GUIA_GROUND_TRUTH.md`; la de anotación local es `GUIA_ETIQUETADO.md`.

`evaluation/score.py` calcula precisión, recall y F1, con intervalo bootstrap por documento, para métricas, calificaciones y factores, más alertas, tokens y latencia.

## Fuera de este programa

No hay interfaz web ni API HTTP. El historial es SQLite, no PostgreSQL. Los PDF no se versionan.
