# Estado de las specs

Registro de cierre de cada spec, con su id. Lo lee el agente antes de empezar una spec (parate, en `README.md` de
esta carpeta), así que cada fila es corta: la última columna tiene como máximo 160 caracteres (lo comprueba
`backend/tests/test_docs.py`). Los desvíos, las decisiones y las cifras de cada spec cerrada van a
[`historial.md`](historial.md), bajo `## <orden> · <spec>`.

Estados:
- `pendiente`: no se empezó o está en curso. La spec siguiente no puede empezar.
- `cerrada`: la Verificación pasó entera.
- `omitida`: la persona decidió no hacerla. El motivo es obligatorio.

| Orden | Spec | Estado | Fecha | Desvíos o motivo |
|---|---|---|---|---|
| 01 | D00 · Congelar los experimentos y abrir el paquete del sistema | cerrada | 2026-11-25 | Sources de torch en experimentos; CLI Typer con lista cerrada. |
| 02 | D0b · Ingesta con Docling en el paquete nuevo | cerrada | 2026-11-25 | Carpeta por hash del PDF y la config; unión de tablas en el manifest; `doc_id` con lista blanca. |
| 02b | D0c · Experimentos en su propia carpeta: configuración y artefactos | cerrada | 2026-11-25 | Excepción al congelamiento: solo rutas de config y artefactos de experimentos. |
| 02c | D0d · Corpus y ground truth de experimentos en su carpeta | cerrada | 2026-11-25 | Sin archivo de spec. Excepción al congelamiento: rutas del corpus y el ground truth de experimentos. |
| 03 | D01 · Reglas sobre Docling | cerrada | 2026-11-26 | Solo FIX y Moody's; `doc_id` con CUIT; contrato 0.2 «todo entra»; observaciones de la corrida. |
| 03b | D07a · Base SQLite: registro final, staging y texto | cerrada | 2026-11-26 | Fuera de orden. SQLite con registro final, staging y texto; carga dentro de `extraer`. |
| 03c | D07b · Secciones normalizadas de los fragmentos | cerrada | 2026-11-26 | Taxonomía de 17 secciones; títulos falsos corregidos; `otra` ≤ 5 %. |
| 03d | D07c · Tipografía: jerarquía de títulos y negritas de inicio de párrafo | cerrada | 2026-11-26 | PyMuPDF para la tipografía (archivo de tipografía aparte); dos niveles más el rótulo. |
| 03e | D07d · Jerarquía de títulos: títulos partidos, nivel por tamaño, portada de Moody's y rótulos | cerrada | 2026-11-26 | Títulos partidos, nivel por tamaño, portada de Moody's y `sin_titulo` por calificadora. |
| 03f | D0e · Benchmark del extractor del sistema | cerrada | 2026-11-29 | Partición del catálogo por emisor; `not_stated` = `null`; línea de base de las reglas. |
| 03g | D0f · Descarga de informes de la CNV | cerrada | 2026-11-28 | Sin archivo de spec. Descarga sin Playwright; búsqueda global; lista de salteadas. |
| 03h | D0g · Partición desarrollo, benchmark y holdout | cerrada | 2026-11-28 | Sin archivo de spec. Partición híbrida: `dev`/`test` por emisor y `holdout` por fecha. |
| 03i | D0h · Agente de monitoreo y alertas (MVP: downgrade) | cerrada | 2026-11-28 | Fuera de orden. LangGraph híbrido, control de citas en código, `monitorear` solo con `dev`. |
| 03j | D01c · Nota de emisor única | cerrada | 2026-11-28 | Fuera de orden. La tabla gana; «desde» a `pendiente`; unicidad por tipo y alcance. |
| 03k | D0i · Salida del monitoreo: notas por informe, configuración y tiempos | cerrada | 2026-11-29 | Sin archivo de spec. Notas por informe en la salida; `modelo` con la configuración entera. |
| 03l | D0j · Las ejecuciones del monitoreo en la base | cerrada | 2026-11-29 | Fuera de orden. Ejecuciones del monitoreo en la base; `ejecutado_en` en UTC. |
| 03m | D0k · Deploy que reextrae, estado del deploy y descarga de la base | cerrada | 2026-11-29 | Fuera de orden. El deploy reextrae según `deploy/rutas-*.txt`; descarga de la base. |
| 04 | D01b · Respaldo LLM acotado | cerrada | 2026-11-30 | `completado/`; propuestas en `propuesta_llm`; tope de USD 5 por corrida. |
| 05 | D04 · LLM solo para texto (factores) | cerrada | 2026-12-01 | Fuera de orden. Factores en `completado/` con 3 lecturas; `category`/`polarity` opcionales. |
| 06 | D10 · Calculadora de ratios | cerrada | 2026-12-01 | Fuera de orden. Subpaquete `ratios/`; un derivado no entra si el ratio está publicado. |
| 06b | D01d · Reglas: tablas que no se ubican y rótulos sin alias | cerrada | 2026-12-01 | Fuera de orden. Continuación de tablas partidas en las reglas; ubicación por encabezado; alias nuevos. |
| 07 | D02 · Validación y señales de confianza | cerrada | 2026-12-01 | Sin confianza del LLM; duplicados D10 consistentes solo en SQLite (mayor precisión); `etiquetas.jsonl` y tabla solo en `dev`; suma `docs/metricas.md`. |
| 08 | D03 · Router | cerrada | 2026-12-01 | Router en código y gate por grupo y versión; `modelo_respondio` en `propuesta_llm`; sin tests de experimentos (no toca experimentos). |
| 08b | D03b · Vigilancia de la autonomía | cerrada | 2026-12-01 | Módulo `vigilancia.py`; migración `0012`; señales en `router/*.json`; sin tests de experimentos ni `test_ui_smoke`. |
| 08c | D05 · Staging de lo pendiente | cerrada | 2026-12-02 | Filas `null` sin migración; `0013`: la calculadora no aprueba lo pendiente; verificación cortada a 15 min (249 informes). |
| 08c2 | D05b · Re-auditoría a ciegas y acuerdo entre revisores | cerrada | 2026-12-02 | Migración 0014 (`ronda`), sorteo 20 % sobre etiquetas del gate, mismo revisor con aviso, pestaña a ciegas y acuerdo en `autonomia`. |
| 08d | D0l · El catálogo de informes en la base | cerrada | 2026-12-02 | Catálogo SQLite v16 y respaldo CSV. Producción ve todos los informes. Migración, visibilidad y despliegue verificados con revisión independiente. |
| 08e | D0n · Comandos en paralelo con un solo escritor en la base | cerrada | 2026-12-02 | `extraer` y `cargar --run` en procesos `spawn` con un escritor (8,8–9,2× en 200 `dev`); cierre de corrida en la web; Linux y macOS por documentación y CI. |
| 08f | D0o · Deploy sin reextracción y con respaldo de la base | cerrada | 2026-12-02 | Deploy sin reextraer, copia previa al migrar y versión en la web. Verificación del servidor en la carga inicial. |
| 09 | D07 · Base de datos: métricas versionadas con identidad propia | cerrada | 2026-12-02 | SQLite v17 con UUID por dato y versiones por etapa. Al completar, se comprueba la lectura original aun si el LLM cambió el período. |
| 09b | D07e · Revisión humana sobre las métricas versionadas | cerrada | 2026-12-02 | Revisión por UUID y versión en v17. Corrección manual de BOLDT verificada en la ficha y en la bandeja. |
| 09c | D07f · Correcciones de la revisión de D0o, D07 y D07e | cerrada | 2026-12-02 | SQLite v18. Recarga protegida, control antes del LLM, retiros por UUID, nombre humano por CUIT y tercera revisión ante discrepancias. |
| 09c2 | D07g · Calculadora, interfaz y trazabilidad de las corridas | cerrada | 2026-12-02 | Ratios por período, nueva revisión desde la ficha, cierres recuperables, SHA desde el primer build y respaldo previo a la primera migración. |
| 09d | D0p · Base de producción, base de testing y respaldo diario | cerrada | 2026-12-02 | Pestañas por base, respaldo diario y Testing con lectores activos. Deploy con fallo registrado. Restauración verificada en Windows y Linux. |
| 09e | D0q · Carga inicial de la base de producción | pendiente | | Implementación v19. Falta verificar ensayo, carga GPU/LLM, traspaso, copias y primer ciclo en la VM. Comandos en deploy/carga-inicial.md. |
| 09f | D06b · La web de la demo: bandeja como lista de tareas, recorte del PDF y buscador | cerrada | 2026-12-03 | Web en 5 páginas con ingreso (y la base), tema Índigo y tarjetas propias; adaptada a v19; una revisión humana alcanza (sin tercera persona). |
| 09g | D08a · Flujo en vivo de un informe desde la web | cerrada | 2026-12-03 | `oversaight flujo` y página «En vivo». Corrida real en CPU: 2 min 35 s. La descarga reusa un PDF que bajó otra base. |
| 09h | D06c · Trazabilidad técnica del monitoreo y alertas de la ficha en la web | pendiente | | Implementada sobre las tarjetas HTML de D06b; falta la comprobación visual de la Verificación. |
| 10b | D13 · Seguimiento de la calidad en el tiempo | pendiente | | |
| 11 | D06 · Revisión humana y persistencia | cerrada | 2026-11-29 | Streamlit sobre `oversaight.revision`; tabla `decision` extendida; CSV batch diferido. |
| 12 | D11 · Historial del emisor | pendiente | | |
| 12b | D0m · Ground truth y evaluación del monitoreo | pendiente | | |
| 13 | D12 · Motor de alertas | pendiente | | |
| 14 | D08 · Agente orquestador | pendiente | | |
| 15 | D09 · Capa de consulta | pendiente | | |
