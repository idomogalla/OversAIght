# Distancia al objetivo

Tres documentos, cada uno con un solo trabajo:

| Documento | Qué responde |
|---|---|
| [`assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`](assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md) | Qué se propuso el 29 de octubre de 2026 |
| [`SPECS.md`](SPECS.md) | Qué hace el programa hoy |
| Este archivo | Qué falta, qué ya está y qué quedó fuera |

La arquitectura se restauró a esa propuesta: el commit que acotó el contrato inicial a EBITDA y a la alerta de cambio de nota, anterior a la reescritura que la mezcló con el código. No se edita para describir el programa. Si el grupo cambia de objetivo, una nota al inicio de ese archivo, con fecha y motivo.

`Decisión` vale `pendiente`, `hecho`, `superado` o `fuera de alcance`. Superado: el programa ya hace más que esa versión y no se vuelve atrás. Fuera de alcance: este programa no lo construye.

Cuando cambia el comportamiento, en el mismo cambio se actualizan la fila de acá y, si cambia lo que el programa hace, `SPECS.md`. Se toca solo la fila afectada.

## Ya resuelto

- **Ingesta por hash.** El mismo PDF no se reprocesa salvo `force` (`pipeline.py`). Hecho.
- **Contrato inicial (sección 6.2, `schema_version` 0.1).** Pedía solo EBITDA y ratings (nota, moneda, descripción). Hoy el contrato es el v0.2: 13 métricas, perspectiva, acción, nota anterior, factores y evidencia (`schema.py`). Superado. El vigente es el de `SPECS.md`.
- **Alerta de esta versión (sección 8.4).** Pedía solo upgrade o downgrade, con el contrato en `workflow/oversaight_workflow/outputs.py`. Ese paquete no está. `alerts.py` cubre cambio de nota con notches, perspectiva, retiro, umbral, variación de un ratio y reexpresión. Los montos en pesos no se comparan entre informes. Superado.
- **Baselines y métricas (sección 9).** Hay B1, B1.5 y B2 sobre el mismo contrato, con precisión, recall, F1, bootstrap por documento, tokens y latencia. Hecho, sobre el contrato v0.2 y no sobre el corte de solo EBITDA.
- **Entorno (sección 14).** Hay un `Dockerfile` que corre el pipeline. Hecho para un contenedor.

## Pendiente

### Revisión humana (sección 5)

- **Objetivo:** ingesta autónoma con router determinístico (aprobar, reintentar, derivar, bloquear). La cola muestra el fragmento, el valor y el motivo. La decisión humana vuelve al catálogo.
- **Hoy:** `router.py` asigna `approved`, `pending_review` o `blocked`. El reintento está en el loop de `agent.py`. No hay cola, ni estados `rejected` o `superseded`, ni una decisión que actualice el catálogo.
- **Distancia:** falta la cola y el cierre de la decisión.
- **Decisión:** pendiente.

### Ground truth y tiempo humano (secciones 9 y 10)

- **Objetivo:** 30–50 filas de EBITDA de Morixe y ACA, muestra difícil con dos anotadores y adjudicación, y minutos de revisión de la salida del sistema por documento.
- **Hoy:** 9 informes (Camuzzi / FIX y Mercado Pago / Moody's), en el contrato v0.2, con `status: reviewed` y un revisor en `review_log.csv`. Esos minutos son del armado del ground truth, no de la revisión de B1, B2 o el agente. `GUIA_ETIQUETADO.md` todavía dice que el estado es `prefilled_needs_review` y pide una muestra `adjudicated`.
- **Distancia:** falta el segundo anotador, la adjudicación, alinear la guía con los JSON, y medir minutos por sistema.
- **Decisión:** pendiente.

### Comparabilidad (sección 8.2)

- **Objetivo:** una función determinística que devuelva `COMPARABLE`, `COMPARABLE_AFTER_EXPLICIT_TRANSFORM`, `NOT_COMPARABLE` o `UNKNOWN`, con motivos, y que separe discrepancia del mismo período de variación económica.
- **Hoy:** no existe esa función. `alerts.py` aplica reglas fijas: mismo emisor y agencia, ratios entre informes, montos solo dentro del mismo informe, y `data_restatement` si el mismo período cambia de valor. Las observaciones `pending_review` también pueden generar alerta (`usable_status`), marcadas `unvalidated`.
- **Distancia:** falta la política explícita y limitar las alertas a lo aprobado.
- **Decisión:** pendiente.

### Catálogo (sección 7)

- **Objetivo:** la sección dice que no entra en el contrato inicial. Si el extractor pasa de EBITDA a varias métricas, el control es definición versionada, alias, abstención (`UNKNOWN`) y aceptación determinística. El modelo no crea conceptos.
- **Hoy:** `catalog.py` tiene 13 ids y alias por agencia. El modelo elige un id. `agency_specific` está en la definición y ningún módulo lo lee: la comparación entre agencias no ocurre porque las alertas buscan el informe anterior de la misma agencia.
- **Distancia:** falta el catálogo versionado, la abstención y usar el flag, o sacarlo de la ficha si la misma agencia alcanza.
- **Decisión:** pendiente.

### Parseo (secciones 3 y 4)

- **Objetivo:** Docling conserva tablas, celdas y procedencia. Un preparador genérico arma candidatos. B2 es otro extractor, solo para comparar.
- **Hoy:** `parsing.py` usa `pdftotext -layout`, y si no está, pdfplumber o pypdf. No guarda un DoclingDocument. B2 lee la tabla en ARS por posición y alias exacto.
- **Distancia:** falta Docling, o anotar en la propuesta que el parseo de esta etapa es `pdftotext`.
- **Decisión:** pendiente.

### Agente de consulta (sección 11)

- **Objetivo:** un chat que responde desde observaciones aprobadas, con herramientas de lectura y cálculo. Si adjuntan un PDF, primero corre la ingesta.
- **Hoy:** el agente de `agent.py` extrae un informe. No hay conversación, herramientas de consulta ni estado por hilo.
- **Distancia:** falta ese agente. No es el mismo que el de extracción.
- **Decisión:** pendiente.

### Evaluación por etapas (sección 9.2)

- **Objetivo:** variantes E1 (Docling + LLM + Pydantic), E2 (catálogo, validación, historial) y E3 (router y revisión humana), además de B1 y B2.
- **Hoy:** se comparan B2, B1, B1.5 y el agente. No hay corridas separadas E1, E2 y E3. El agente junta herramientas, validación, historial y router.
- **Distancia:** faltan las ablaciones, o una nota de que el experimento vigente es agente contra B1, B1.5 y B2.
- **Decisión:** pendiente.

## Fuera de alcance

Lo dice `SPECS.md`: no hay interfaz web ni API HTTP, el historial es SQLite y los PDF no se versionan.

- **PostgreSQL, pgvector y la vista `v_series_aprobadas` (secciones 3 y 6).** El historial es SQLite (`store.py`): JSON crudo en `extraction_run` y filas en `rating_obs`, `metric_obs`, `factor_obs` y `alert`.
- **Streamlit, FastAPI y Docker Compose con worker (secciones 3.5 y 11.8).** El uso es `make` y el comando `oversaight`.
- **`workflow/`.** La propuesta lo cita como lugar del contrato de alertas. El único pipeline es `agent/`.
