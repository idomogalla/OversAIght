# Distancia al objetivo

Tres documentos, cada uno con un solo trabajo:

| Documento | Qué responde |
|---|---|
| [`assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`](assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md) | La propuesta inicial, del 29 de octubre de 2026 |
| [`SPECS.md`](SPECS.md) | Qué hace el programa hoy |
| Este archivo | Qué falta, qué ya está y qué quedó fuera |

La arquitectura es el documento original (`feat: documento de arquitectura`). Los ejemplos son Morixe, ACA, CGC, Grimoldi, Sullair y Termoeléctrica. Camuzzi no figura ahí: es el corpus con el que corre el programa ahora. El documento de `assets/` no se edita para describir el código. Si el grupo cambia de objetivo, una nota al inicio, con fecha y motivo.

`Decisión` vale `pendiente`, `hecho`, `superado` o `fuera de alcance`. Superado: el programa ya hace más que esa versión y no se vuelve atrás. Fuera de alcance: este programa no lo construye.

Se toca solo la fila afectada.

## Ya resuelto

- **Ingesta por hash.** El mismo PDF no se reprocesa salvo `force` (`pipeline.py`). Hecho.
- **Alcance de la primera iteración (sección 12.1).** Pedía ventas, EBITDA, margen, deuda, deuda/EBITDA, rating de emisor, perspectiva y una muestra de factores, cada uno con período, moneda, escala y evidencia. El contrato v0.3 de experimentos cubre eso y suma métricas (`schema.py`). Hecho, con otro contrato: no hay `match_status`, `confidence` ni `local_id`, y `period_end` es obligatorio (en el contrato 0.2 del sistema es opcional).
- **Alertas (sección 8.4).** Pedía caída de EBITDA, cambio de nota o de perspectiva y cercanía a un umbral, solo sobre series validadas. El modelo redacta y no decide. `alerts.py` cubre cambio de nota con notches, perspectiva, retiro, umbral, variación de un ratio y reexpresión. Los montos en pesos no se comparan entre informes. Hecho en los tipos. Que también entren observaciones `pending_review` queda en la fila de comparabilidad. En el sistema, `oversaight monitorear` (MVP) detecta en código la baja de la nota de emisor de largo plazo con datos vigentes, y un agente LangGraph explica las causas con citas que el código controla; el JSON deja cada informe con sus notas vigentes, la configuración del agente y los tiempos, y cada ejecución, con o sin alerta, queda también en la base (`monitoreo` y sus causas), que la web muestra. Los demás tipos de D12 siguen pendientes. Para que la detección compare una sola nota, la extracción deja a lo sumo una nota de emisor vigente por informe, tipo y alcance: lo dudoso va a `pendiente` (spec D01c).
- **Baselines y métricas (sección 9).** Hay B1, B1.5 y B2, con precisión, recall, F1, bootstrap por documento, tokens y latencia. Hecho. B1.5 no estaba en la propuesta.
- **Entorno (sección 14).** Hay dos `Dockerfile`: el de experimentos corre el pipeline y el de la raíz, el sistema. Hecho para un contenedor.

## Pendiente

### Descubrimiento automático (sección 11.7)

- **Objetivo:** un adaptador de una fuente con sus restricciones documentadas; un scheduler llama a la ingesta con jobs idempotentes y reintentos, y un cambio del sitio es una falla de adquisición.
- **Hoy:** `oversaight descargar` es el adaptador de la CNV (HTTP público, sin API oficial): lee la búsqueda global de calificaciones, registra en la base SQLite del servidor los informes nuevos, sus fuentes y las presentaciones salteadas, regenera ambos CSV de respaldo, con reintentos, y deja cada falla en `eventos.jsonl`. El disparo es un cron del sistema operativo; no encadena `ingestar` ni `extraer`.
- **Distancia:** falta encadenar la descarga con la ingesta y la extracción, y un scheduler propio si el cron no alcanza.
- **Decisión:** pendiente.

### Revisión humana (sección 5)

- **Objetivo:** ingesta autónoma con router determinístico (aprobar, reintentar, derivar, bloquear). La cola muestra el fragmento, el valor y el motivo. La decisión humana vuelve al catálogo.
- **Hoy:** la capa `oversaight.revision` (capa 6) y la app web Streamlit (`frontend/app.py`) permiten revisar informes pendientes, datos con señales, bloqueados, conflictos tras reproceso y duplicados (`clave_repetida`), con buscador FTS5 en vivo sobre el informe, parseo en convención argentina, re-auditoría a ciegas en segunda ronda (sorteo reproducible del 20 % sobre `auditoria_azar` y `candidato_en_calibracion`, sin cambiar lo vigente ni el gate) y ficha de emisor. Todas las acciones (`confirmar`, `corregir`, `no_esta`, `resolver_duplicado`) se persisten solo-alta en `decision` (SQLite, con `ronda` desde v14) con `duracion_seg` y copia de `motivo`/`grupo`/`version` desde `pendiente`, y se aplican en `v_*_vigente` solo desde `ronda = 1`. La revisión oculta los 39 del holdout fuera de producción. El router determinístico (`router.py`, D03) reparte entre aprobar, revisar y bloquear según la tabla de reglas, `cerrado_candidato`, `config/sistema/autonomia.yaml` y sorteo reproducible (5 % auditoría, 10 % `null_confirmado`); la vigilancia automática (`vigilancia.py`, D03b) baja grupos a `calibration` en `autonomia_baja` ante alarma B (indicadores sin etiquetas fuera de banda con n ≥ 30) o alarma C (ventana de 150 `auditoria_azar` con cota > 2 %) sin reescribir `config/`, y `oversaight autonomia` muestra gate, modo del yaml y efectivo, indicadores, bajadas y acuerdo entre revisores (acción, kappa y exacto).
- **Distancia:** las filas `null`, la cola por puntaje, la revisión a ciegas (primera y segunda ronda con acuerdo entre revisores) y el recálculo de derivados al decidir un operando ya están (D05 y D05b); el subcomando batch CSV `revisar`, el exportador de propuestas al GT y `calibration` quedan diferidos en `docs/abierto.md`.
- **Decisión:** hecho para la UI HITL, persistencia sobre `decision`, router D03, vigilancia D03b y staging + re-auditoría D05/D05b.

### Ground truth y tiempo humano (secciones 9 y 10)

- **Objetivo:** 30–50 observaciones de Morixe y ACA, muestra difícil con dos anotadores y adjudicación, y minutos de revisión de la salida del sistema por documento.
- **Hoy:** 126 informes en cinco CSV de `data/experimentos/ground_truth/` (fuera de git): 8.373 observaciones, 619 notas, 896 factores y 84 eventos. 124 están `reviewed` y 2 `adjudicated`. `review_log.csv` queda en local; los minutos que hay son del armado del ground truth, no de la revisión de B1, B2 o el agente.
- **Distancia:** falta medir minutos por sistema sobre la salida, y anotar el holdout: 39 informes desde el 2026-05-01, sorteados y listados en `docs/particion.md`, que se miden una sola vez al cerrar. Los 126 se reparten por emisor entre desarrollo (16 emisores) y benchmark (10). La muestra chica de la propuesta quedó atrás.
- **Decisión:** los seis CSV de `data/sistema/ground_truth/` cubren los informes, calificaciones y métricas de los 250 PDF de `dev` del piloto de D01b, con 160 de FIX y 90 de Moody's, más los 55 de FIX y Moody's de los 126 que no estaban (9 de `dev` y los 46 de `test`), copiados de `data/experimentos/ground_truth/` con el `doc_id` del catálogo. Es la referencia de `oversaight evaluar`; no va a git (trae texto de los informes) y se comparte desde el Drive del grupo. El registro conserva la evidencia del cotejo y el sorteo de auditoría. Los 305 informes tienen el alcance de factores completo según la guía `0.4-sistema` de `SPECS.md`, con cotejo desde el PDF. Los 30 informes de la muestra sorteada se auditaron contra sus PDF con agentes. El registro deja constancia de las correcciones y de las decisiones de la persona sobre las condiciones de baja.

### Comparabilidad (sección 8.2)

- **Objetivo:** una función determinística que devuelva `COMPARABLE`, `COMPARABLE_AFTER_EXPLICIT_TRANSFORM`, `NOT_COMPARABLE` o `UNKNOWN`, con motivos, y que separe discrepancia del mismo período de variación económica.
- **Hoy:** no existe esa función. `alerts.py` aplica reglas fijas: mismo emisor y agencia, ratios entre informes, montos solo dentro del mismo informe, y `data_restatement` si el mismo período cambia de valor. Las observaciones `pending_review` también pueden generar alerta (`usable_status`), marcadas `unvalidated`.
- **Distancia:** falta la política explícita y limitar las alertas a lo aprobado.
- **Decisión:** pendiente.

### Catálogo (sección 7)

- **Objetivo:** definiciones versionadas, alias aprobados y abstención (`UNKNOWN`). El modelo elige un id de los que se le pasan. El backend acepta o rechaza. El modelo no crea conceptos.
- **Hoy:** `catalog.py` tiene 14 ids y alias por agencia (el modelo elige un id; `agency_specific` no existe en el sistema). El subpaquete `ratios/` calcula en `Decimal` cuatro ratios derivados (`margen_ebitda`, `deuda_total_ebitda`, `deuda_neta_ebitda`, `cfo_deuda`, solo donde no están publicados) y las tres comparaciones de coherencia intra-informe (margen, deuda neta contra bruta y mismo dato en dos tablas).
- **Distancia:** falta versionar el catálogo y la abstención (`UNKNOWN`).
- **Decisión:** pendiente.

### Parseo (secciones 3 y 4)

- **Objetivo:** Docling conserva tablas, celdas y procedencia. Un preparador genérico arma candidatos. B2 es otro extractor, solo para comparar.
- **Hoy:** en experimentos, `parsing.py` usa `pdftotext -layout` (o pdfplumber o pypdf) y B2 lee la tabla en ARS por posición y alias exacto. En el sistema, Docling es el único parser: `oversaight ingestar` guarda el DoclingDocument con la procedencia de cada ítem y tabla, más la tipografía del PDF (niveles de título y rótulos), y `oversaight extraer` lee tablas y notas por perfil y variante de diseño (solo FIX y Moody's Local), sin posición en caracteres, incluida la continuación de una tabla en la página siguiente. Lo que falta queda `null` y pendiente; `oversaight completar` le pide a un LLM solo esos `null`, a ciegas los datos con incidencia y los factores cualitativos sobre `fundamentos` y `sensibilidad` (con prompt y versión propios, emparejando tres lecturas por solapamiento de citas y absteniéndose en categoría o polaridad ante empate sin mayoría), verifica en Python la cita literal en el fragmento y deja todo `pendiente` con una marca (`llm_propuesta_verificada`, `null_confirmado` o `llm_agotado`), guardado en `propuesta_llm` para que la reextracción no lo pierda; las llamadas corren en paralelo, con varios informes a la vez. `validacion.py` y `confianza.py` validan cada ítem (`bloquea`/`revision`), calculan señales determinísticas comprobables en código, `cerrado_candidato` y un puntaje configurable para ordenar la bandeja (nunca confianza declarada por el LLM), los guardan en `confianza/<doc_id>.json` y `pendiente` (migración `0010`), la bandeja los muestra sin exponer el puntaje y los copia a `decision.senales_vistas`, y `base/escribir.py` deduplica en SQLite los repetidos consistentes entre tablas dejando el de mayor precisión. En extracción y recarga de predicciones, varios procesos preparan informes y el principal escribe en SQLite. `oversaight evaluar` mide una corrida contra el ground truth del sistema (305 informes de FIX y Moody's: 259 de `dev` y 46 de `test`, sin `holdout`): todo lo anotado salvo los eventos, también factores (validando `gt_factores.csv` fila a fila) y lo que el sistema todavía no extrae (atributos de nota, `anualizado`); encontrados bien, correctos y F1 por variable y grupo, errores por tipo (la lista, solo de `dev`), correctos por estado de revisión, por método y, de lo del LLM, por origen del pedido y calificadora, costos, partición `dev`/`test` y, solo en `dev`, `etiquetas.jsonl` más la tabla «¿Las señales sirven?» (sin intervalos de confianza).
- **Distancia:** el completado y los factores cualitativos se midieron en un piloto de 305 informes (`reports/experimentos/exp-004b_completado-llm/README.md` y `reports/experimentos/exp-005_factores/README.md`). Falta correr el completado sobre el resto del catálogo, aplicar a lo que propone el LLM la convención de período de las reglas, decidir cómo entran los atributos de nota que verifica y hoy no se aplican, y los intervalos por bootstrap y la evidencia verificada de la sección 10.1 (el cierre automático por `cerrado_candidato` ya opera mediante `router.py` y `config/sistema/autonomia.yaml`).
- **Decisión:** pendiente.

### Agente de consulta (sección 11)

- **Objetivo:** un chat que responde desde observaciones aprobadas, con herramientas de lectura y cálculo. Si adjuntan un PDF, primero corre la ingesta.
- **Hoy:** el agente de `agent.py` extrae un informe. No hay conversación, herramientas de consulta ni estado por hilo.
- **Distancia:** falta ese agente. No es el mismo que el de extracción.
- **Decisión:** pendiente.

### Evaluación por etapas (sección 9.2)

- **Objetivo:** variantes E1 (Docling + LLM + Pydantic), E2 (catálogo, validación, historial) y E3 (router y revisión humana), además de B1 y B2.
- **Hoy:** en experimentos se comparan B2, B1, B1.5 y el agente. No hay corridas separadas E1, E2 y E3. El agente junta herramientas, validación, historial y router. En el sistema, `oversaight evaluar` separa lo de las reglas de lo del completado con LLM (por método, origen del pedido y calificadora, con lo que el LLM completa sobre las incidencias y los atributos que no se aplican): es la medición de la etapa reglas + LLM (EXP-004b y EXP-005).
- **Distancia:** faltan las ablaciones, o una nota de que el experimento vigente es agente contra B1, B1.5 y B2.
- **Decisión:** pendiente.

## Fuera de alcance

Lo dice `SPECS.md`: no hay interfaz web ni API HTTP, el historial es SQLite y los PDF no se versionan.

- **PostgreSQL, pgvector y la vista `v_series_aprobadas` (secciones 3 y 6).** En experimentos, el historial es SQLite (`store.py`): JSON crudo en `extraction_run` y filas en `rating_obs`, `metric_obs`, `factor_obs` y `alert`. El sistema tiene su propia base SQLite, no PostgreSQL, que llena `oversaight extraer`: registro final, staging, fragmentos de texto con FTS5 y, en lugar de `v_series_aprobadas`, las vistas `v_*_vigente` y `v_historial_notas` (`backend/src/oversaight/base/README.md`). Las ejecuciones del monitoreo ya están en la base (`monitoreo`, `v_alerta`). Faltan los vectores (sqlite-vec), los demás tipos de alerta de D12 y las decisiones del router.
- **FastAPI y Docker Compose con worker (secciones 3.5 y 11.8).** La UI HITL corre en Streamlit (`frontend/app.py`) sobre SQLite, sin API HTTP. `compose.yaml` la sirve en un servidor detrás de un túnel de Cloudflare, con un servicio `tareas` que corre la CLI (descargar, ingestar, extraer) por timer, no un worker con cola. El deploy de `main` reextrae la base cuando el diff toca la extracción, marca «falta ingestar» cuando toca la ingesta y deja su estado en `runs/despliegue.json`, que la barra lateral muestra junto con cómo terminaron las últimas corridas y un botón para bajar la base; el resto del pipeline sigue en CLI (`oversaight-exp` y `oversaight`).
