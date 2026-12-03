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
- **Alertas (sección 8.4).** Pedía caída de EBITDA, cambio de nota o de perspectiva y cercanía a un umbral, solo sobre series validadas. El modelo redacta y no decide. `alerts.py` cubre cambio de nota con notches, perspectiva, retiro, umbral, variación de un ratio y reexpresión. Los montos en pesos no se comparan entre informes. Hecho en los tipos. Que también entren observaciones `pending_review` queda en la fila de comparabilidad. En el sistema, `oversaight monitorear` (MVP) detecta en código la baja de la nota de emisor de largo plazo con datos vigentes, y un agente LangGraph explica las causas con citas que el código controla; el JSON deja cada informe con sus notas vigentes, la configuración del agente y los tiempos, y cada ejecución, con o sin alerta, queda también en la base (`monitoreo` y sus causas), que la web muestra. La tarea diaria enlaza el monitoreo a la extracción completada y lo repite cuando una revisión humana cambia lo que detecta. Los demás tipos de D12 siguen pendientes. Para que la detección compare una sola nota, la extracción deja a lo sumo una nota de emisor vigente por informe, tipo y alcance: lo dudoso va a `pendiente` (spec D01c).
- **Baselines y métricas (sección 9).** Hay B1, B1.5 y B2, con precisión, recall, F1, bootstrap por documento, tokens y latencia. Hecho. B1.5 no estaba en la propuesta.
- **Entorno (sección 14).** El Dockerfile de experimentos corre el pipeline. El de la raíz construye la imagen del sistema con el SHA del checkout, también en el primer despliegue iniciado por el script anterior.

## Pendiente

### Descubrimiento automático (sección 11.7)

- **Objetivo:** un adaptador de una fuente con sus restricciones documentadas; un scheduler llama a la ingesta con jobs idempotentes y reintentos, y un cambio del sitio es una falla de adquisición.
- **Hoy:** `oversaight descargar` es el adaptador de la CNV (HTTP público, sin API oficial): lee la búsqueda global de calificaciones, registra en la base SQLite del servidor los informes nuevos, sus fuentes y las presentaciones salteadas, regenera ambos CSV de respaldo, con reintentos, y deja cada falla en `eventos.jsonl`. El disparo es un cron del sistema operativo. `oversaight flujo --url|--doc` encadena para un informe la descarga, la ingesta, la extracción, el completado y el monitoreo, en código y uno a la vez; lo lanza la página «En vivo» de la web.
- **Distancia:** el encadenamiento es fijo (sin un orquestador que decida, D08) y de a un informe; falta un scheduler propio si el cron no alcanza.
- **Decisión:** pendiente.

### Revisión humana (sección 5)

- **Objetivo:** ingesta autónoma con router determinístico (aprobar, reintentar, derivar, bloquear). La cola muestra el fragmento, el valor y el motivo. La decisión humana vuelve al catálogo.
- **Hoy:** la capa `oversaight.revision` (capa 6) y la app web Streamlit (`frontend/app.py`) permiten revisar, como una lista de tareas, informes pendientes (corrigiendo el catálogo) y los datos que el router mandó a revisión (`v_bandeja`, una fila por dato con su motivo en palabras), con el recorte del PDF donde está la cita y su renglón resaltado, ✓ para confirmar o corregir y ✗ para «no está», un buscador por nombre, CUIT o `doc_id`, parseo en convención argentina y una página de emisores con su ficha, la historia por UUID de métricas, calificaciones y factores (desde donde se puede revisar de nuevo un dato revisado o descartado) y sus alertas, cada una con la trazabilidad técnica de su monitoreo (modelo, tokens, costo, tiempos y causas descartadas). Cada acción (`confirmar`, `corregir`, `no_esta`) es una versión `revision` nueva del dato, con autor y duración; se exige resolver la cabecera antes de revisar el dato y la versión que vio la persona. Una revisión humana alcanza: si dos de la misma cifra discrepan, queda la más reciente. Corregir o restaurar un operando agrega versiones `calculo` a los derivados cuyo valor, período o evidencia cambian; si los períodos discrepan, la bandeja lo avisa en el operando. La base (Producción, Testing o un archivo local) se elige al entrar. La re-auditoría a ciegas está desactivada para el MVP. La revisión oculta los 39 del holdout fuera de producción. El router determinístico (`router.py`, D03 con la tabla de D07) aprueba solo la lectura limpia de las reglas: todo lo que tocó el LLM va a revisión (`llm`), y una métrica sin cierre de período, con `duda_router`. La autonomía por grupo está desactivada (`autonomia.yaml`, `activa: false`): el gate, las bajadas y la vigilancia (`vigilancia.py`, D03b) quedan en el código sin uso hasta adaptarlos al esquema de métricas versionadas.
- **Distancia:** las filas `null`, la cola por puntaje y el recálculo de derivados al decidir un operando ya están (D05); la re-auditoría a ciegas con acuerdo entre revisores (D05b) se desactivó para el MVP; el subcomando batch CSV `revisar`, el exportador de propuestas al GT y `calibration` quedan diferidos en `docs/abierto.md`.
- **Decisión:** una revisión humana alcanza; ante dos que discrepan queda la más reciente (sin tercera persona). La ficha incluye factores y retiros con su UUID relacionado. La base v18 protege el nombre humano por CUIT y evita que una recarga sustituya la extracción vigente. La vigilancia (D03b) y la re-auditoría a ciegas (D05b) quedan desactivadas.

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
- **Hoy:** `catalog.py` tiene 14 ids y alias por agencia (el modelo elige un id; `agency_specific` no existe en el sistema). El subpaquete `ratios/` calcula en `Decimal` cuatro ratios derivados (`margen_ebitda`, `deuda_total_ebitda`, `deuda_neta_ebitda`, `cfo_deuda`, solo donde no están publicados y cuando coinciden cierre, meses y tipo de período) y las tres comparaciones de coherencia intra-informe (margen, deuda neta contra bruta y mismo dato en dos tablas).
- **Distancia:** falta versionar el catálogo y la abstención (`UNKNOWN`).
- **Decisión:** pendiente.

### Parseo (secciones 3 y 4)

- **Objetivo:** Docling conserva tablas, celdas y procedencia. Un preparador genérico arma candidatos. B2 es otro extractor, solo para comparar.
- **Hoy:** en experimentos, `parsing.py` usa `pdftotext -layout` (o pdfplumber o pypdf) y B2 lee la tabla en ARS por posición y alias exacto. En el sistema, Docling es el único parser: `oversaight ingestar` guarda el DoclingDocument con la procedencia de cada ítem y tabla, más la tipografía del PDF (niveles de título y rótulos), y `oversaight extraer` lee tablas y notas por perfil y variante de diseño (solo FIX y Moody's Local), sin posición en caracteres, incluida la continuación de una tabla en la página siguiente. Lo que falta queda `null` y pendiente; `oversaight completar` le pide a un LLM solo esos `null`, a ciegas los datos con incidencia y los factores cualitativos sobre `fundamentos` y `sensibilidad` (con prompt y versión propios, emparejando tres lecturas por solapamiento de citas y absteniéndose en categoría o polaridad ante empate sin mayoría), verifica en Python la cita literal en el fragmento y deja todo `pendiente` con una marca (`llm_propuesta_verificada`, `null_confirmado` o `llm_agotado`), guardado en `propuesta_llm` para que `completar` lo vuelva a aplicar sin pagarlo después de reextraer; las llamadas corren en paralelo, con varios informes a la vez. `validacion.py` y `confianza.py` validan cada ítem (`bloquea`/`revision`), calculan señales determinísticas comprobables en código, `cerrado_candidato` y un puntaje configurable para ordenar la bandeja (nunca confianza declarada por el LLM), los guardan en `confianza/<doc_id>.json` y en la versión `ruteo` de cada dato en la base, la bandeja los muestra sin exponer el puntaje y cada revisión queda en el historial del UUID, y `base/escribir.py` deduplica en SQLite los repetidos consistentes entre tablas dejando el de mayor precisión. En extracción y recarga de predicciones, varios procesos preparan informes y el principal escribe en SQLite. `oversaight evaluar` mide una corrida contra el ground truth del sistema (305 informes de FIX y Moody's: 259 de `dev` y 46 de `test`, sin `holdout`): todo lo anotado salvo los eventos, también factores (validando `gt_factores.csv` fila a fila) y lo que el sistema todavía no extrae (atributos de nota, `anualizado`); encontrados bien, correctos y F1 por variable y grupo, errores por tipo (la lista, solo de `dev`), correctos por estado de revisión, por método y, de lo del LLM, por origen del pedido y calificadora, costos, partición `dev`/`test` y, solo en `dev`, `etiquetas.jsonl` más la tabla «¿Las señales sirven?» (sin intervalos de confianza).
- **Distancia:** el completado y los factores cualitativos se midieron en un piloto de 305 informes (`reports/experimentos/exp-004b_completado-llm/README.md` y `reports/experimentos/exp-005_factores/README.md`). Falta correr el completado sobre el resto del catálogo, aplicar a lo que propone el LLM la convención de período de las reglas, decidir cómo entran los atributos de nota que verifica y hoy no se aplican, y los intervalos por bootstrap y la evidencia verificada de la sección 10.1 (el cierre automático por `cerrado_candidato` quedó desactivado en D07: lo del LLM lo ve una persona).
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

- **PostgreSQL, pgvector y la vista `v_series_aprobadas` (secciones 3 y 6).** En experimentos, el historial es SQLite (`store.py`): JSON crudo en `extraction_run` y filas en `rating_obs`, `metric_obs`, `factor_obs` y `alert`. El sistema tiene su propia base SQLite, no PostgreSQL, que llenan `oversaight extraer` y `completar`: cada métrica, calificación y factor con un UUID y una fila por etapa (reglas, LLM, router, revisión), las ejecuciones que las escribieron, fragmentos de texto con FTS5 y, en lugar de `v_series_aprobadas`, las vistas `v_*_vigente` y `v_bandeja` (`backend/src/oversaight/base/README.md`). Antes de agregar versiones, `completar` contrasta los datos y la evidencia de las reglas con los de la extracción vigente, incluso cuando el LLM intervino. Las decisiones del router quedan en la base (versión `ruteo`), y las ejecuciones del monitoreo también (`monitoreo`, `v_alerta`). Faltan los vectores (sqlite-vec) y los demás tipos de alerta de D12.
- **FastAPI y Docker Compose con worker (secciones 3.5 y 11.8).** La UI HITL corre en Streamlit (`frontend/app.py`) sobre SQLite, sin API HTTP. `compose.yaml` la sirve en un servidor detrás de un túnel de Cloudflare, con un servicio `tareas` que corre la CLI por timer (descargar, ingestar, extraer, completar y monitorear las extracciones pendientes), no un worker con cola. El deploy de `main` actualiza el código sin tocar los datos (reextraer es manual), migra la base con una copia previa y deja su registro en `runs/despliegue.json`, que la barra lateral muestra con el resultado del intento (y un botón para reintentar el fallido), las últimas corridas y la versión y descarga de la base elegida. Producción y Testing comparten una web. El respaldo diario guarda siete copias además de la inicial. El resto del pipeline sigue en CLI (`oversaight-exp` y `oversaight`).
