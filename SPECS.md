# Especificación del pipeline

El programa que corre es el de experimentos: el paquete `oversaight-experimentos` (`backend/experimentos/`), congelado. Esta especificación describe lo que hace hoy; el paquete del sistema (`backend/src/oversaight/`) suma su parte a medida que la construye (hoy, la ingesta, las reglas de extracción y la base SQLite: sección «Sistema»). El diseño más largo está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`. La propuesta inicial, del 29 de octubre de 2026, está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`. La distancia entre las dos está en `DISTANCIA.md`. Si se contradicen, manda el código y esta ficha.

## Recorrido

```
PDF → parseo (parse_pdf: pdftotext de poppler, o los artefactos de Docling con --parser docling)
    → agente con herramientas → validación → router → SQLite → alertas determinísticas
```

`parse_pdf` (`parsing.py`) usa solo el `pdftotext` de poppler e ignora el de xpdf. Sin poppler, usa `pdfplumber` o
`pypdf` con un WARNING, y `--parser pdftotext` falla. Con `--parser docling` no convierte nada: lee los artefactos
que dejó la ingesta.

La ingesta con Docling (`oversaight-exp parsear --all` o `--doc <doc_id>`) deja `artifacts/experimentos/ingesta/<doc_id>/` con el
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

`data/experimentos/corpus/manifest.csv` fija los informes y la partición, en la columna `split`. La partición es temporal:
`dev` son los informes hasta 2025 (107) y `test` los de 2026 (19). Todos los sistemas procesan el corpus en orden
cronológico; `--split dev|test|all` elige qué se puntúa.

Cada corrida de `predict` registra el parser efectivo (`parser`) en `runs/<corrida>/meta.json` y en cada
predicción y, con `docling`, el `config_hash` de la ingesta; `zero_shot_pdf` queda con `parser: null`. Sin
`--run-name`, la carpeta se llama `<sistema>[_<modelo>][_<parser>][_s<n>]`: el `/` y el `:` del modelo pasan a
`-`, y el parser no va en `zero_shot_pdf`. `--resume` sobre una carpeta con predicciones de otro parser, o sin
`parser`, falla con `ParserDistinto` sin procesar nada.

El ground truth está en cinco tablas CSV de `data/experimentos/ground_truth/`, con columnas en español: una fila por dato,
con su página y su cita. Se editan a mano y son la única fuente del evaluador, que arma `ReportExtraction`
en memoria. La guía de formato y de anotación, con las cifras del ground truth, es `backend/experimentos/GUIA_GROUND_TRUTH.md`.
`load_ground_truth` rechaza, con `archivo:línea`, una fila fuera del alcance de su informe.

`evaluation/score.py` calcula precisión, recall y F1, con intervalo bootstrap por documento, para métricas,
calificaciones y factores, más alertas, tokens, llamadas, costo y latencia por informe. El costo es el que informa
la API y, si no viene, el que sale de `config/experimentos/precios.yaml`. Las citas se verifican con el parser de cada corrida
(el de `runs/<corrida>/meta.json`; sin el campo, el de `parse_pdf`), con caché por `(parser, doc_id)`, y el
reporte suma la fila «Parser». Sin poppler, una corrida con `parser: pdftotext` falla en vez de cambiar de backend.

Solo se puntúa lo que el ground truth anota en cada informe, según `data/experimentos/ground_truth/gt_informes.csv`:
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
    → artifacts/ingesta/<doc_id>/<config_hash[:12]>/
    → documento.leer(carpeta): ítems y tablas con su procedencia
```

- **Reutilización:** la carpeta se nombra por el `doc_id` y, adentro, por el hash de la configuración, así
  que otra configuración u otra versión quedan en otra subcarpeta y nunca leen un artefacto ajeno. Se reutiliza
  si el manifest coincide en el `sha256` del PDF y el `config_hash` completos, salvo `--force`; si el PDF de un
  `doc_id` cambió, se reconvierte en la misma carpeta. El `doc_id` es el nombre de la carpeta. Solo se aceptan
  letras, dígitos y `-` o `_` entre ellos, y no un nombre reservado de Windows (`CON`, `NUL`, `COM1`…). Así
  queda la misma carpeta en Windows y en Linux, siempre dentro de `artifacts/ingesta/`. Otro `doc_id` se rechaza.
- **Conversión:** `device: auto` usa CUDA, MPS o CPU. La primera pasada va sin OCR; si alguna página queda bajo
  `umbral_caracteres_pagina`, se reconvierte con el OCR de zonas de Docling (`paginas_ocr` dice qué páginas lo
  dispararon).
- **Artefacto:** el `DoclingDocument` sin modificar, las figuras, un markdown por página (con encabezados y pies),
  un CSV por tabla unida y el manifest, que se escribe al final. Las tablas que Docling parte entre páginas
  (página siguiente, mismo ancho, sin fila de períodos) se unen al leer, según los grupos del manifest.
- **Lectura:** `documento.leer` devuelve cada ítem con texto, etiqueta, página, `bloque_ref`, `bbox`, capa
  (`body` o `furniture`) y orden de lectura, y cada tabla con su grilla (cada celda con su `bbox`, si Docling lo
  dio), la página de cada fila, el `bbox` de cada fragmento y su orden de lectura.
- **Registro:** cada corrida deja `runs/<run_id>/eventos.jsonl` (etapas `documento`, con su posición en la corrida, que el log muestra como «(3/126)», `hash`, `conversion` y `escritura`; un
  error trae tipo, mensaje y traceback) y `runs/<run_id>/resumen.json`. Un PDF que falla no frena a los demás, y
  el comando sale con 1.

## Sistema: reglas de extracción

```
oversaight extraer --doc <doc_id> | --all
    → artefacto vigente de la ingesta (sin él, error «sin ingerir»; no hace falta el PDF)
    → perfil de la calificadora (config/sistema/perfiles/) y su variante de diseño
    → ubicar las tablas → leer registros crudos → construir el contrato del sistema
    → runs/<run_id>/predictions/<doc_id>.json, reglas/<doc_id>.json, observaciones.csv y meta.json
    → base SQLite (etapa `base`): informe, registro final, staging y fragmentos

oversaight cargar --run <run_id>
    → la misma escritura en la base desde runs/<run_id>/predictions/ y la ingesta, sin reextraer
```

- **Contrato del sistema 0.2** (`backend/src/oversaight/schema.py`): parte del contrato v0.3, pero **todo entra**.
  El período se guarda como figura (`period_raw`, «2T 2022») y lo que el informe no dice queda `null`: cierre,
  meses o tipo del período, escala de un monto, instrumento de una nota, emisor del informe. Un dato incompleto
  o incoherente no se rechaza: lleva `revision.estado = "pendiente"` y el motivo en `revision.senales`.
  Cada valor de las reglas lleva `metodo_extraccion = "regla"`, `origin = "extracted"`, página, cita literal,
  `bloque_ref` y `bbox`.
- **Perfiles:** uno por calificadora. Cada uno trae una lista ordenada de variantes de diseño (Moody's: `anexo` y
  `portada`; FIX: `integral`; el sistema trabaja solo con estas dos), con las regex de período, escala, nota, fecha,
  emisor y tipo de informe, y cómo se leen la perspectiva, la acción y el instrumento (tipo, moneda y escalas). Las
  regex se validan al cargar. La variante es la primera cuyo `detectar` aparece en el cuerpo; sin variante, el
  informe sale sin tabla ubicada y lo avisa el log.
- **Tablas:** se leen las tablas cuyo contexto (textos previos y encabezado) coincide con una zona de la variante,
  resumen y anexo incluidos. La fila se reconoce por los alias del catálogo y del perfil, comparados por su clave
  canónica (`exacto`, o `parcial` sin los paréntesis). La columna, por el período de su encabezado: las filas de
  período se juntan («2021» + «12 meses»), un año suelto toma el mes de cierre del contexto o de una fila de la
  tabla («año fiscal finalizado en octubre»), un año móvil sin fin toma el de la columna interina más cercana, y
  lo que no figura no se supone. La única convención es la del perfil (`ejercicio`: en Moody's, «Jun-2024» solo
  es un ejercicio de 12 meses), y la celda queda marcada `periodo_por_convencion`. La escala, la moneda y la base salen del contexto y de las filas de título, también a mitad de
  tabla.
- **Notas:** en celdas y en ítems del cuerpo. El instrumento sale de la misma fila, del mismo ítem o del ítem
  anterior del bloque; la perspectiva, de la nota («AA+.ar/EST»), de su columna o del ítem siguiente. La acción
  solo se lee junto a su nota. Una tabla de «calificaciones anteriores» da la nota anterior. Cada nota se comprueba
  contra la versión vigente de su escala (`config/sistema/escalas.yaml`) en la fecha del informe.
- **Construir:** todo registro entra a la extracción. Las señales son `periodo_sin_encabezado`,
  `periodo_sin_cierre`, `periodo_sin_meses`, `periodo_sin_tipo`, `monto_sin_escala`, `ltm_no_dura_12`,
  `nota_sin_instrumento`, `instrumento_sin_escala`, `sin_fecha_del_informe`, `nota_fuera_de_escala` e
  `informe_sin_emisor`; con alguna, el dato queda `pendiente` para el agente o la revisión humana. La convención
  del perfil deja `periodo_por_convencion` con estado `automatico`. Solo lo que el contrato no puede representar
  (una cita de menos de 3 caracteres) queda pendiente en `reglas/<doc_id>.json` con su error. «nT AAAA» son 3n meses; más de
  12 meses no es una duración (es un año mal leído).
- **Salida:** `predictions/<doc_id>.json`, con la extracción en el contrato del sistema;
  `reglas/<doc_id>.json`, con cada registro crudo (rótulo, encabezado, literal, procedencia, alias y coincidencia,
  números en la celda, período reconocido, estado y ruta o error) y los campos `null` con su fragmento y su
  `bloque_ref`; `runs/<run_id>/observaciones.csv`, una fila por valor de todos los informes (`doc_id, indicador,
  etiqueta_original, valor_literal, valor, unidad, moneda, escala, base_monetaria, fecha_cierre, meses,
  tipo_periodo, periodo_original, pagina, estado_revision, senales`, con el vocabulario del ground truth en
  `unidad` y `tipo_periodo`), que después cargan staging y la base. El evento de fin de la etapa `reglas` trae
  perfil, variante y conteos, sin texto del informe.
- **Base:** un archivo SQLite (`OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`) con el esquema en
  `backend/src/oversaight/base/migraciones/` (`PRAGMA user_version`). Cada informe se reemplaza entero en una
  transacción, y su evento de fin trae el estado y los conteos.
  - El informe queda `aprobado`, o `pendiente` con sus señales: `sin_extraccion`, `sin_cuit` y `cuit_invalido`
    (el CUIT sale del catálogo y se comprueba su dígito verificador), `sin_fecha`, `fecha_invalida` (no existe en
    el calendario), `fecha_no_coincide` (la fecha impresa vale solo si coincide con la del `doc_id`, `-AAAAMMDD` o
    `_AAAA-MM-DD`; si no, se guarda la del `doc_id`) y las del contrato.
  - Registro final (`hecho`, `nota`, `factor`): los datos con `revision.estado` distinto de `pendiente` de un
    informe aprobado. Los valores van en `TEXT` y se leen como `Decimal`.
  - Staging (`pendiente`): lo demás, con el objeto del contrato en JSON, la ruta del dato y sus señales (más
    `clave_repetida` si dos datos con la misma clave natural dicen otra cosa).
  - `decision`: solo de alta, no se borra al reprocesar. Las vistas `v_hecho_vigente` y `v_nota_vigente`
    aplican la última decisión y marcan `conflicto` si el valor reextraído cambió. Una decisión sobre una clave
    repetida no aplica. Todavía ningún comando escribe en `decision` (lo hará la revisión, D06).
  - Fragmentos: el texto de la capa body por sección (`title` o `section_header`), sin tablas, furniture ni descargo
    legal, con FTS5 sin acentos y una **categoría de sección** (`config/sistema/secciones.yaml`). Ver «Categorías de
    sección», abajo.
  - Las lecturas (`base.leer`) van por la conexión de solo lectura y ven solo lo publicado antes de la fecha de
    corte.

### Categorías de sección

Cada fragmento lleva una categoría, igual para todas las calificadoras. La lista es cerrada y salió de recorrer los
1922 informes de FIX y Moody's del catálogo. Las temáticas usan los nombres de `catalog.FACTOR_CATEGORIES` donde el
tema coincide; el resto son bloques del informe.

| Grupo | Categoría | Qué cubre |
|---|---|---|
| Temática | `soporte_accionista` | soporte del grupo o del accionista, sponsors |
| | `posicion_competitiva` | perfil del negocio, posición competitiva, escala, segmentos, operaciones, clientes, producción |
| | `riesgo_regulatorio_sectorial` | riesgo y estabilidad del sector, marco regulatorio, tarifas, concesiones |
| | `rentabilidad_flujos` | rentabilidad, flujo de fondos, costos, inversiones de capital |
| | `endeudamiento_liquidez` | liquidez, estructura de capital, deuda, fondeo, apalancamiento, política financiera |
| | `entorno_macro` | contexto macroeconómico |
| | `gobierno_corporativo` | administración y accionistas, estructura societaria, dividendos, estrategia |
| Bloque | `fundamentos` | factores relevantes (FIX); resumen, fortalezas y debilidades crediticias (Moody's) |
| | `sensibilidad` | qué podría subir o bajar la calificación |
| | `riesgos` | factores de riesgo de la compañía o del proyecto |
| | `esg` | factores ESG, ambientales y sociales; «Gobierno corporativo» de Moody's |
| | `instrumentos` | características de los instrumentos, obligaciones negociables, acciones |
| | `calificaciones` | dictamen y tablas de calificaciones, con sus notas |
| | `anexo_financiero` | resumen financiero, información contable, principales indicadores |
| Texto fijo | `metodologia_glosario` | metodología, criterios, glosario, información considerada, definiciones, fuentes |
| | `administrativo` | analistas, contactos, servicio al cliente, informes relacionados, portada |
| | `otra` | lo que ninguna regla reconoce |

Cómo se asigna (`base.fragmentos` con las reglas de `secciones`):
1. El título se normaliza (minúsculas, sin tildes, sin paréntesis, sin la numeración de un anexo ni la puntuación
   final) y se le quitan los prefijos («Principales aspectos crediticios», «Análisis de los factores estándares…»);
   un título que es solo un prefijo queda entero.
2. Un título falso no abre sección y su texto sigue en la anterior. Lo es si una regex de `falsos` lo reconoce
   (encabezados como «Finanzas Corporativas» o «Argentina», oraciones como «La Perspectiva es Estable.», gráficos,
   celdas, fechas, correos), si queda vacío, si es el comienzo de un encabezado o pie del mismo informe, o si se
   repite en 3 páginas o más.
3. Cada texto va bajo el último título de su página o de la anterior cuya franja horizontal se superpone con la
   suya: la barra lateral de la portada no se queda con el texto de la columna principal. Si ninguno se superpone,
   o falta la caja, va bajo el último título.
4. La categoría es la de la primera regla que reconoce el título, primero las de la calificadora y después las
   comunes; si ninguna, `otra`. Las calificadoras fuera de alcance usan solo las comunes.
5. El descargo legal no se guarda: va desde el texto (párrafo, ítem de lista o nota) que abre una regex de
   `descargo` hasta el próximo título real; un título falso no lo corta.

`base.leer.buscar` filtra por categoría; sin categoría, saltea el texto fijo (`metodologia_glosario` y
`administrativo`). No hay jerarquía de títulos: Docling da todos en el mismo nivel.

## Fuera de este programa

No hay interfaz web ni API HTTP. El historial es SQLite, no PostgreSQL. Los PDF no se versionan.
