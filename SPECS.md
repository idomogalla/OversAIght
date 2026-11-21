# Especificación del pipeline

El programa que corre es el paquete `oversaight-agent`. Esta especificación describe lo que hace hoy. La propuesta inicial, del 29 de octubre de 2026, está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`. La distancia entre las dos está en `DISTANCIA.md`. Si se contradicen, manda el código y esta ficha.

## Recorrido

```
PDF → parseo (pdftotext -layout) → agente con herramientas
    → validación → router → SQLite → alertas determinísticas
```

Reingestar el mismo PDF, mismo hash, no lo reprocesa salvo `force`. La autonomía está en la extracción. Validar, rutear y alertar es Python.

El comando es `oversaight` (`make ingest`, `make agent`, `make b1`, `make b15`, `make b2`, `make eval`).

## Contrato v0.2

`ReportExtraction` en `agent/oversaight_agent/schema.py`. `schema_version` es `"0.2"`. Lo producen el agente, B1, B1.5 y B2, y es el objeto del ground truth.

| Parte | Qué guarda |
|---|---|
| `report` | Razón social, agencia (`FIX SCR`, `Moody's Local AR`, `Otra`), fecha `YYYY-MM-DD`, tipo de informe |
| `ratings` | Instrumento, tipo, nota literal, perspectiva, acción, nota anterior si este informe la dice |
| `metrics` | Un id del catálogo, el rótulo original, el valor literal, período `YYYY-MM`, duración y tipo (`fiscal_year`, `interim`, `ltm`) |
| `factors` | Driver o disparador de suba o de baja, categoría, polaridad y una síntesis |
| evidencia | En cada uno: página y cita literal de esa página |

El modelo transcribe `value_raw`. Python calcula el número. Un monto exige escala (`miles`, `millones`, …). Un porcentaje o un múltiplo no lleva escala. Un año móvil dura 12 meses.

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

El ground truth está en `data/ground_truth/`. Los 9 JSON están en `reviewed`, con un revisor. La guía es `GUIA_ETIQUETADO.md`; todavía describe el estado `prefilled_needs_review` y pide una muestra `adjudicated`.

`evaluation/score.py` calcula precisión, recall y F1, con intervalo bootstrap por documento, para métricas, calificaciones y factores, más alertas, tokens y latencia.

## Fuera de este programa

No hay interfaz web ni API HTTP. El historial es SQLite, no PostgreSQL. Los PDF no se versionan.
