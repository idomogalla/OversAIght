# Especificación del pipeline

El programa que corre es el de experimentos: el paquete `oversaight-experimentos` (`backend/experimentos/`), congelado. Esta especificación describe lo que hace hoy; el paquete del sistema (`backend/src/oversaight/`) suma su parte a medida que la construye (hoy, la ingesta, las reglas de extracción, la base SQLite y la evaluación: secciones «Sistema»; el texto, en «Texto narrativo»). El diseño más largo está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`. La propuesta inicial, del 29 de octubre de 2026, está en `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_1.md`. La distancia entre las dos está en `DISTANCIA.md`. Si se contradicen, manda el código y esta ficha.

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

## Sistema: descarga de la CNV

```
oversaight descargar [--desde AAAA-MM-DD]
    → ResultadosBusquedaGlobal?busqueda=Empresas, de a 1000 filas, de la más nueva a la más vieja, hasta --desde
    → filas con descripObjeto = Empresas: una presentación por URL, salvo las con URL registrada en la base
    → publicview: CUIT y razón social (`denominacion`) del emisor y GUID del adjunto en el XML embebido
    → GetPublicValetKey → POST DownloadBlob → PDF
    → data/corpus/pdf/{cuit}_{AAAA-M-D}_{RAZON_SOCIAL}.pdf y su fila en catalogo (SQLite)
```

- **Nombre y `doc_id`:** el PDF se nombra como el scraper de TT1, con la razón social del XML (mayúsculas, solo
  `[A-Z0-9_]`, 50 caracteres; pierde las tildes) y la fecha de la búsqueda, que es la de la tabla de cada emisor.
  Si ese nombre ya es de un informe de otra calificadora (mismo emisor y día), se le agrega `_{CAL}` al final
  (`…_VMOS_S_A_FIX.pdf`); el resto de los nombres no cambia. El `doc_id` es `CUIT-EMISOR-CAL-AAAAMMDD`: EMISOR es el que ese CUIT ya usa en el catálogo
  o, si es nuevo, la primera palabra del nombre limpio; CAL y `agency` salen del nombre de la calificadora en la
  CNV (`SIN_DETECTAR`/`SD` si no está en la tabla de `descarga.py`).
- **Fila nueva:** `catalogo` guarda `doc_id`, `archivo`, `sha256`, `razon_social`, `cuit`, `calificadora`,
  `fecha`, `split` y `fuentes`. Desde el 2026-05-01 (`HOLDOUT_DESDE`) la descarga asigna `produccion`.
  Para fechas anteriores usa `dev` o `test` si el emisor pertenece a ese grupo, o `produccion` para uno nuevo.
- **Fuentes:** una lista JSON de URL por PDF. Una presentación salteada porque
  su `doc_id` ya está (mismo emisor, calificadora y día, aunque la razón social venga escrita distinto), porque
  ya hay un PDF con ese nombre o porque su `sha256` ya está, suma su URL a la fila de ese PDF: no se vuelve a revisar. Sin `--desde` se recorre todo el
  histórico de la búsqueda (unos 13 pedidos) y solo se lee lo que no está en `fuentes` ni en las salteadas.
- **Salteadas sin fila:** una presentación sin CUIT del emisor (algunos fideicomisos financieros), con el adjunto
  vacío en la CNV o con el nombre de un PDF que está en la carpeta pero no en el catálogo y es otro archivo (otro
  `sha256`) se saltea con aviso y su URL va a la tabla `cnv_salteada` (`url`, `motivo`, `fecha`), que también
  cuenta como vista. Las bases comparten la carpeta de PDF: si el de la carpeta es el mismo que el de la CNV (lo
  bajó otra base), se reusa y solo se suma la fila.
- **Respaldo:** al terminar la descarga o con `oversaight exportar --catalogo`, se regeneran `data/corpus/manifest.csv` y
  `data/corpus/cnv_salteadas.csv` con reemplazo atómico por archivo. `oversaight cargar --catalogo`
  restaura ambas tablas en una transacción y exige que `catalogo` esté vacía.
- **Errores:** sin razón social, un blob que no es PDF o un error HTTP tras 3 reintentos (429 y 5xx, con `Retry-After`) van a `eventos.jsonl` y la corrida sigue; termina con código 1.
  Pausa de 1 s entre pedidos. En los eventos, `doc_id` es el id de la presentación; el `doc_id` del catálogo va
  como `informe` en el evento de fin.
- No corre `ingestar` ni `extraer`.

## Sistema: ingesta con Docling

El paquete del sistema (`backend/src/oversaight/`) tiene su propia entrada, sin nada de experimentos:

```
oversaight ingestar --doc <doc_id> | --all | --pendientes [--force]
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
- **Tipografía:** después de convertir o de reutilizar el artefacto, la etapa `tipografia` lee el PDF con
  PyMuPDF y deja tipografia.json (si falta, si es de otra versión o con `--force`), sin reconvertir ni tocar
  docling.json ni el `config_hash`: el nivel de cada título, los títulos partidos y los rótulos en negrita
  (reglas en «Texto narrativo»). documento.md se regenera con eso aplicado (`##`/`###` y el rótulo en negrita).
  Si PyMuPDF no abre el PDF, el error queda como evento `error` en `eventos.jsonl` y el documento sigue sin
  tipografía (no cuenta como fallido; ver «Texto narrativo»).
- **Lectura:** `documento.leer` devuelve cada ítem con texto, etiqueta, página, `bloque_ref`, `bbox`, capa
  (`body` o `furniture`) y orden de lectura, y cada tabla con su grilla (cada celda con su `bbox`, si Docling lo
  dio), la página de cada fila, el `bbox` de cada fragmento y su orden de lectura. Aplica tipografia.json en el
  formato de Docling (`level` del título; el título partido, unido en su primera línea; `InlineGroup` con el
  rótulo en negrita y el resto del párrafo, que conserva su `self_ref`) y da el `nivel` de cada título y el
  `rotulo` de cada párrafo, que sigue en su texto.
- **Registro:** cada corrida deja `runs/<run_id>/eventos.jsonl` (etapas `documento`, con su posición en la corrida, que el log muestra como «(3/126)», `hash`, `conversion`, `escritura` y `tipografia`; un
  error trae tipo, mensaje y traceback) y `runs/<run_id>/resumen.json`. Un PDF que falla no frena a los demás, y
  el comando sale con 1.

## Sistema: reglas de extracción

`extraer` y la carga de `runs/<run_id>/predictions/` con `cargar --run` aceptan `--procesos N` y `OVERSAIGHT_PROCESOS`.
Cada proceso prepara un informe con una conexión de lectura. El principal escribe los resultados a medida
que llegan, en una transacción por informe, y conserva el último nombre impreso por CUIT según el orden
de entrada. También escribe los eventos, el resumen y el CSV de observaciones. En el CSV se conserva el orden
de las métricas de cada informe y los informes aparecen por orden de entrega. El evento de documento identifica
su posición de entrada. Un error registra el traceback y el lote sigue con los
demás. En `extraer`, `runs/<run_id>/meta.json` registra la cantidad de procesos usada, el reloj y el commit de la
corrida.
Con Ctrl+C se cancelan los trabajos que lo admiten y se terminan de escribir los ya iniciados. Toda corrida termina con un evento `cierre` (`completa` o `cortada`, con el
motivo), que la barra lateral de la web muestra.

```
oversaight extraer --doc <doc_id> | --all | --pendientes [--force]
    → saltea el informe que ya está en la base, salvo --force (hace falta tras cambiar reglas, perfiles o escalas)
    → artefacto vigente de la ingesta (sin él, error «sin ingerir»; no hace falta el PDF)
    → perfil de la calificadora (config/sistema/perfiles/) y su variante de diseño
    → ubicar las tablas → leer registros crudos → construir el contrato del sistema
    → runs/<run_id>/predictions/<doc_id>.json, reglas/<doc_id>.json, observaciones.csv y meta.json
    → base SQLite (etapa `base`): una ejecución nueva con las versiones `reglas` (o `calculo`) y `ruteo` de cada
      dato, con UUID nuevos, y los fragmentos; lo del LLM vuelve con `completar` («completado con LLM», abajo)

oversaight cargar --run <run_id>
    → importa predictions/ de extraer con la ingesta si el informe carece de extracción
    → omite ratios históricos que mezclaban períodos y conserva la huella de la predicción original completa
    → si <run_id> ya es la extracción vigente, compara con su predicción original y saltea la idéntica
    → si difiere la predicción o hay otra extracción vigente, da error; el reemplazo requiere extraer --force
    → para trasladar el trabajo de completar y la revisión humana se copia la base SQLite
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
  informe sale sin tabla ubicada y lo avisa el log. Emisor, fecha y tipo de informe se buscan en la primera
  página; los patrones de fecha se prueban en el orden del perfil, cada uno sobre toda la página. En FIX el
  primero es el pie de la portada («Informe de Calificación | 7 diciembre 2022»), que es la fecha de publicación:
  sin él, la regla tomaba la primera fecha del texto (una cancelación de deuda, un vencimiento) y el informe
  quedaba pendiente con `fecha_no_coincide`. En Moody's, la nota de la portada nombra a la calificadora antes
  que al emisor («… Agente de Calificación de Riesgo S.A., Registro No.3 …»): una sociedad seguida de «Registro»
  o de «("Moody´s…» no es el emisor. Un emisor que no termina en tipo de sociedad (una cooperativa, una
  sucursal) queda `null` y lo completa el LLM.
- **Tablas:** se leen las tablas cuyo contexto (textos previos y encabezado) coincide con una zona de la variante,
  resumen y anexo incluidos (en Moody's, también la que trae el año móvil, «Últ. 12 meses», en el encabezado,
  aunque Docling deje el título después; esa zona mira solo el encabezado, no mira la portada, que resume el
  anexo, y la tabla queda sin título). Una tabla que no ubica ninguna zona se une a la anterior, como une la ingesta una
  tabla partida (una sola tabla, con el `bloque_ref` de la primera parte), si esta está ubicada (no por una
  zona de portada), termina en la página previa, tiene las mismas columnas, y en el medio no hay un título ni
  un texto que anuncie otra tabla (empieza con «Anexo» o coincide con una zona; un encabezado o pie de página,
  fuera del cuerpo o repetido en otra página a la misma altura, no cuenta): el «Resumen Financiero» de FIX que sigue en otra página sigue con sus
  períodos, escala, moneda y cierre, y donde empieza la segunda rige lo que declara su contexto («(millones de
  USD, …)»). La fila se reconoce por los alias del catálogo y del perfil, comparados por su clave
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
- **Nota de emisor única** (una por informe, tipo y alcance de moneda):
  - si una tabla da la nota de emisor de un tipo y alcance, las del texto de ese tipo y alcance no se leen;
  - en «bajó a X desde Y», Y es la nota anterior y no se lee como otra, para cualquier instrumento. Solo las
    notas de emisor de ese ítem quedan pendientes con la señal `nota_con_desde` (cuál es la vigente lo revisará
    el LLM de D01b); la de una obligación negociable entra sin señal;
  - la clave natural de una nota de emisor es tipo y alcance, sin el texto del instrumento: dos notas de emisor
    distintas del mismo tipo y alcance van las dos a `pendiente` con `clave_repetida`. Así quedan, por ejemplo,
    la nota de un accionista que las reglas leen como del emisor: reconocer a un tercero queda para el LLM;
  - en Moody's, «emisor en ME» es moneda extranjera. En FIX el alcance queda `unspecified`, porque su escala
    `(arg)` es nacional y el informe no dice moneda.
- **El glosario no es fuente de ninguna variable:** no se leen notas ni se ubican tablas de métricas en una
  sección `metodologia_glosario` (la sección de cada ítem o tabla sale de `seccionado`, por orden de lectura, la
  misma que usan los fragmentos), y no se lee una nota en un párrafo de definición, que empieza con la nota y dos
  puntos («Categoría A(arg): "A" nacional implica…», dentro del dictamen de FIX; «→ BBB.ar: …» en Moody's).
  `administrativo` no entra en la regla: en Moody's incluye la caja de notas de la portada.
- **Construir:** todo registro entra a la extracción. Las señales son `periodo_sin_encabezado`,
  `periodo_sin_cierre`, `periodo_sin_meses`, `periodo_sin_tipo`, `monto_sin_escala`, `ltm_no_dura_12`,
  `nota_sin_instrumento`, `instrumento_sin_escala`, `sin_fecha_del_informe`, `nota_fuera_de_escala` e
  `informe_sin_emisor`; con alguna, el dato queda `pendiente` para el agente o la revisión humana. La convención
  del perfil deja `periodo_por_convencion` con estado `automatico`. Solo lo que el contrato no puede representar
  (una cita de menos de 3 caracteres) queda pendiente en `reglas/<doc_id>.json` con su error. «nT AAAA» son 3n meses; más de
  12 meses no es una duración (es un año mal leído).
- **Salida:** `predictions/<doc_id>.json`, con la extracción en el contrato del sistema (incluidos los derivados de `ratios/`, sin choque de clave natural); `confianza/<doc_id>.json`, con la evaluación de `validacion.py` y `confianza.py` (`bloquea`/`revision`, señales determinísticas, `cerrado_candidato`, `faltantes` y `puntaje`; la tabla que las reglas unieron con su continuación se valida unida, con el contexto de cada parte, y `tabla_partida_entre_paginas` marca solo el dato cuyo período sale de un encabezado de otra página, la una la ingesta o las reglas); `router/<doc_id>.json`, con la decisión y motivo de cada dato y cada `null` del LLM; `reglas/<doc_id>.json`, con cada registro crudo (rótulo, encabezado, literal, procedencia, alias y coincidencia, números en la celda, período reconocido, estado y ruta o error) y los campos `null` con su fragmento y su `bloque_ref`; `runs/<run_id>/observaciones.csv`, una fila por valor de todos los informes (`doc_id, indicador, etiqueta_original, valor_literal, valor, unidad, moneda, escala, base_monetaria, fecha_cierre, meses, tipo_periodo, periodo_original, pagina, estado_revision, senales, origen`, con el vocabulario del ground truth en `unidad` y `tipo_periodo`), que después carga la base. El evento de fin de la etapa `reglas` trae perfil, variante y conteos, sin texto del informe.
- **Ratios derivados y comparaciones (`ratios/`):** al armar la extracción (`extraer` y `completar`), se calculan en `Decimal` (sin `float`) `margen_ebitda` (cualquier columna), `deuda_total_ebitda`, `deuda_neta_ebitda` y `cfo_deuda` (solo columnas de 12 meses) con operandos utilizables (no `null` y sin cota `<`/`>`) de la misma tabla y columna (`bloque_ref` y `column`), con el mismo cierre, duración en meses y tipo de período, y la misma moneda y base (una desconocida junto a una conocida no calcula: `moneda_distinta`) y escalas conocidas, que se llevan a unidades, o todas sin escala (sin escala junto a una con escala: `escala_distinta`), siempre que esa columna ni otra tabla del informe publiquen esa clave natural. Entran al final de `metrics` con `origin = "derived"`, `metodo_extraccion = "regla"`, la evidencia de sus operandos, sin escala y con estado heredado (`pendiente` con señal `operando_pendiente` si un operando está `pendiente`, también si un operando repite su clave natural con otro contenido, que la base manda a `pendiente` con `clave_repetida`, salvo que cada contenido esté en otra tabla y todos sean el mismo valor en escala base (`ratios.derivados.claves_resueltas`, la regla de «mismo dato en dos tablas») y ninguna copia esté `pendiente`, porque entonces la base guarda solo la más precisa, aprobada; si no, `automatico`, aunque un operando esté `corregido` o `confirmado`). Además expone las tres comparaciones intra-informe (`consistente`, `inconsistente` o `no_calculable` con razón): margen publicado contra fórmula (1 pp), deuda neta contra bruta (+0,05x si `deuda_total_ebitda > 0`) y mismo dato en dos tablas (`bloque_ref` distintos, tolerancia de una unidad del último dígito en la escala de la cifra menos precisa).
- **Base:** un archivo SQLite (`OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`) con el esquema en
  `backend/src/oversaight/base/migraciones/` (`PRAGMA user_version`). Tablas, columnas, claves y vistas:
  `backend/src/oversaight/base/README.md`. Cada informe se escribe en una transacción, y su evento de fin trae
  el estado y los conteos.
  - **Datos versionados** (migraciones 17 y 18): `metrica`, `calificacion` y `factor` guardan una fila por etapa de
    cada dato (`reglas`, `llm`, `ruteo`, `revision`, `reauditoria`, `calculo`), con PK `(<dato>_id, version)`:
    el UUID se asigna al insertar el dato y `version` suma uno por etapa. Cada fila copia la anterior y le
    agrega lo suyo; son de solo alta. La vigente es la última sin contar las de `reauditoria`. Una métrica a la
    que el LLM le completa el período conserva su UUID: se reconoce por su posición en la lista de las reglas
    (`ruta`).
  - **Ejecuciones.** `ejecucion` guarda comando, commit disponible, inicio y fin. En `extraer` y `completar`
    también guarda el hash de la configuración de ingesta. `monitorear` registra el inicio antes de detectar cambios. `descargar`, `extraer` y
    `monitorear` conservan la hora de cierre también si salen con una excepción. Si SQLite está bloqueada,
    la siguiente apertura de escritura recupera esa hora. La imagen conserva el SHA del checkout desde su
    primer build, incluso cuando el script anterior omite el argumento `OVERSAIGHT_COMMIT`.
    Reextraer crea una ejecución con UUID nuevos. Las revisiones se hacen de nuevo.
    `catalogo.extraccion_id` marca la extracción vigente y las vistas `v_*_vigente` solo ven sus datos.
    Lo anterior queda en la base.
  - **Informe pendiente:** emisor, calificadora y fecha salen del catálogo. Si falta la extracción, el CUIT o
    una fecha válida, o si la fecha impresa no es la del catálogo (`sin_extraccion`, `sin_cuit`,
    `cuit_invalido`, `sin_fecha`, `fecha_invalida`, `fecha_no_coincide`), todos sus datos van a revisión con
    motivo `informe_pendiente`. La fecha impresa queda en `catalogo.fecha_impresa`; la razón social impresa, en
    `emisor.nombre`. Un informe sin emisor leído (`informe_sin_emisor`) no queda pendiente: el emisor sale del
    catálogo.
  - **Router** (`router.decidir`, en orden): informe pendiente → `revisar` (`informe_pendiente`); incidencia
    `bloquea` de `validacion.py` → `bloquear` (`bloqueado`); dos lecturas de la misma cifra con otro valor →
    `revisar` (`duplicado`); todo lo que tocó el LLM → `revisar` (`llm`; un `null` del LLM, `llm` si lo
    confirmó o `llm_agotado`); un dato de regla con duda (`pendiente` en la extracción, sin método, con
    incidencias, un factor sin categoría o polaridad, o una métrica no derivada sin `period_end`) → `revisar`
    (`duda_router`); si no, `aprobar`. Lo escribe la versión `ruteo` con señales, `confianza`,
    `cerrado_candidato`, `puntaje`, `ruteo` y `motivo`. El comando deja los conteos del router en
    `eventos.jsonl` y `runs/<run_id>/router/<doc_id>.json`.
  - **Duplicados:** dos métricas de la misma ejecución con igual concepto, período, meses, tipo y moneda (la
    clave natural) son la misma cifra leída dos veces: si dicen lo mismo se guarda una; si no, las dos van a
    revisión (`duplicado`, señal `clave_repetida`). Si están una vez en cada tabla y todos los pares son
    `consistente` (`ratios.derivados.claves_resueltas`, la regla de `comparar_dos_tablas`), se guarda solo la
    de mayor precisión; la extracción cruda queda intacta en `runs/<run_id>/predictions/`.
  - **Completado y revisión.** Antes de pedir lecturas y al escribir, se compara la extracción original con las
    reglas de hoy. Cuando dos UUID quedan con igual clave y contenido, cuenta uno. Gana la revisión humana,
    luego la regla intacta y luego la primera posición. La copia recibe un ruteo `retirar` con `igual_a`.
    Una revisión humana alcanza: si dos revisiones discrepan para la misma clave, queda la más reciente y
    la otra se retira con `conflicto_resuelto`. La historia conserva las decisiones.
    Si una respuesta efectiva para la huella actual omite un dato agregado por el LLM, se retira con
    `sin_propuesta`, salvo revisión humana. Un `null` retirado enlaza al reemplazo único. El valor nuevo
    necesita revisión para publicarse. La corrección humana del nombre del emisor prevalece para todo su CUIT.
  - **Autonomía por grupo, desactivada** (`config/sistema/autonomia.yaml`, `activa: false`): el router no
    consulta grupos, la CLI no llama a la vigilancia y `oversaight autonomia` solo avisa que está desactivada.
    El gate (Clopper-Pearson), las bajadas (`autonomia_baja`) y la vigilancia (`vigilancia.py`, alarmas B y C)
    quedan en el código sin uso; para reactivarlos hay que adaptarlos al esquema de la migración 17.
  - Fragmentos: el texto de la capa body por sección, sin tablas, furniture ni descargo legal, con FTS5 sin
    acentos y una categoría de sección. Cómo se arman, de punta a punta: «Texto narrativo», abajo.
  - Las lecturas de métricas y notas (`base.leer`) cuentan los datos aprobados o revisados. `hechos` y
    `buscar` usan la fecha de publicación del catálogo y excluyen la del corte. `buscar` consulta los
    fragmentos de la extracción vigente. `leer.historia(conexion, tipo, dato_id)` devuelve todas las versiones
    de un UUID, también después de reextraer el informe.
  - `propuesta_llm`: las propuestas del completado con LLM, de solo alta y sin clave foránea al catálogo, así
    que reextraer un informe no las borra («completado con LLM», abajo).

## Sistema: completado con LLM

```
oversaight completar (--doc <doc_id> [--doc …] | --all | --pendientes) [--tope-usd N | --sin-tope]        (llama al LLM: tiene costo)
    → las reglas en memoria sobre el artefacto vigente (sin él, error «sin ingerir»)
    → pedidos: los `null` y, a ciegas, los datos con incidencia, cada uno con su fragmento
    → saltea los pedidos que `propuesta_llm` ya respondió con la misma huella y la misma versión
    → por grupo (mismo tipo, origen y fragmento): 3 lecturas de un `null`, 1 de una incidencia, hasta el tope
    → verificación en Python → marca → propuesta_llm → en la base, sobre la extracción vigente: versiones
      `llm` y `ruteo` de lo que cambió, todo a revisión. Si la lectura de las reglas previa a las propuestas
      difiere de la guardada al extraer, pide reextraer y conserva las versiones anteriores.
    → runs/<run_id>/predictions/, confianza/<doc_id>.json, completado/<doc_id>.json, eventos.jsonl (un evento `llm` por llamada) y meta.json
```

- **Qué se pide** (`completado/pedidos.py`). Origen `null`: una métrica ausente de una tabla ubicada (fragmento: la
  tabla) o dada como «-» o «n.a.» (la fila); emisor y fecha no leídos (la primera página); ninguna nota leída (el
  texto de la categoría `calificaciones`); la acción `not_stated` y la perspectiva o la nota anterior `null` de una
  nota leída (el texto de `calificaciones`, todas las notas del informe en una llamada, numeradas). Origen
  `incidencia`: un dato `pendiente` o con `clave_repetida`, con su tabla o el texto de `calificaciones`; a una nota
  se le suma el bloque (tabla o párrafo) de cada cita de las reglas que no está en esa sección, como la tabla de la
  portada de Moody's (sin la sección, solo esos bloques). El pedido nombra el campo, el período tal como figura y, en una nota con incidencia, solo su
  tipo y alcance, sin nombrar lo que las reglas no determinaron (tipo vacío, alcance `unspecified`); **nunca el
  valor ni el instrumento que leyeron las reglas** fuera del fragmento. Sin extracción (otra calificadora, sin datos del informe) no hay pedidos, ni
  pedidos de métricas sin la tabla que espera el perfil. La **huella** de un pedido es el hash de lo que ve el LLM.
- **El modelo** (`config/sistema/agentes/completado.yaml`): GPT-6 Luna por OpenRouter con el proveedor de destino
  fijo (`openai`), sin *fallbacks* y con `require_parameters`; sin `temperature` (Luna no la acepta allí) y la
  lectura `i` con semilla `seed + i`; esfuerzo de razonamiento fijo; salida estructurada estricta
  (`json_schema`, `strict`). El esquema (`completado/esquema.py`) no tiene estado de revisión, método, ubicación ni
  confianza. El prompt está versionado (`completado/prompt.md`, frontmatter `version`). Reintentos propios por
  límite, por conexión y por error 5xx, con espera creciente; otro rechazo del proveedor (400, 401…) o una
  respuesta que el cliente no puede leer no se reintentan. Una respuesta cortada (por largo o por filtro de
  contenido) se pagó: cuenta como una que no cumple el esquema, con su costo, y va a la escalera. El error final no
  lleva la clave ni el texto del proveedor. La **versión** (modelo, destino, esfuerzo, semilla, lecturas y
  prompt del tipo): cambiarla vuelve a preguntar los pedidos afectados (`completado/prompt.md` y
  `completado/prompt_factores.md` se versionan por separado).
- **Verificación** (`completado/verificar.py`): la cita tiene que estar literal en el fragmento (sin mayúsculas,
  tildes ni separadores de celda), tener a lo sumo 400 caracteres y contener el valor como token entero, con su
  signo (`5.904` no verifica contra `(5.904)`, ni `BBB` contra `BBB+(arg)`); la fecha del informe, con su día y
  su año en la cita; el rótulo, el período (si el pedido no lo trae) y el instrumento, estar en el fragmento; el
  valor, ser un número; y el
  dato, cumplir el contrato. Los atributos de una nota traen de 1 a 3 citas, una por parte del dictamen (la
  frase de la acción, el renglón del instrumento en una lista, la perspectiva): cada una literal y de a lo sumo
  400 caracteres, y la nota anterior, entera en alguna. La nota anterior va solo si el informe la nombra como
  anterior: no se deduce de «confirmó» ni del «(*)» de FIX (guía del ground truth) (también la cita y la fecha `AAAA-MM-DD` de los atributos y del informe). Acción,
  perspectiva, tipo, alcance, cierre, escala y moneda no tienen un literal que verificar: entran como los da el
  LLM, `pendiente`. Si la corrección omite algo que la primera respuesta ya había verificado, se conserva; si la
  corrección no se puede leer, queda la primera respuesta entera. La página y el bloque son los del fragmento, nunca los que diga el LLM; si el fragmento es una tabla (unida a su continuación, si las reglas la unieron), la página es la de la fila donde termina la cita (en su primera aparición; si abarca varias filas, la del valor), también en lo guardado al reaplicarlo. Lo que no verifica vuelve al LLM **una vez** con el
  error concreto (la escalera); sin cascada a otro modelo.
- **Marcas** (una por pedido, en `revision.senales`):
  - `llm_propuesta_verificada`: alguna lectura trae un valor verificado; de cada clave natural va el contenido más
    repetido entre las lecturas (empate, el de la primera);
  - `null_confirmado`: un `null` cuyas lecturas dicen todas que no está;
  - `llm_agotado`: ninguna verificó (falló la llamada, no cumplió el esquema o la cita no verificó tras el
    reintento) y no todas dicen que no está. En una incidencia, «no está» también es `llm_agotado`: el LLM nunca
    confirma un `null` sobre un dato que las reglas leyeron.
- **Qué entra a la extracción** (`completado/aplicar.py`), sin aprobar nada: todo lo del LLM queda `pendiente`.
  - Un `null` verificado entra como dato nuevo con `metodo_extraccion = "llm"`. Los atributos de una nota y los
    datos del informe completan solo lo vacío y **solo si ese dato ya estaba `pendiente`**: lo que las reglas
    leyeron sin incidencia sigue en el registro final (y en el monitoreo), y la propuesta queda solo en
    `propuesta_llm` y en `completado/<doc_id>.json`.
  - Una incidencia conserva el valor de las reglas y `metodo_extraccion = "regla"`, con la señal
    `coincide_reglas_llm` si el LLM leyó lo mismo o `difiere_reglas_llm` si no, y una señal `llm_completo_<campo>`
    por cada campo que completó el LLM (también en los atributos de una nota). Si el LLM coincide en todo lo
    que las reglas sí leyeron (escala y moneda, solo en un monto), completa lo que falta (cierre, meses, tipo y, en un monto, escala y moneda; instrumento y su tipo,
    perspectiva, acción, nota anterior); si no, o si coinciden dos que completarían distinto, queda como estaba,
    con la marca. Una nota del LLM responde a la incidencia de su tipo y alcance (un tipo vacío o un alcance
    `unspecified` de las reglas aceptan cualquiera) y, si las reglas leyeron el instrumento, del mismo; si ninguna
    lo nombra igual (las reglas lo leen recortado, «ON»), la de su tipo y alcance con la misma nota que leyeron las
    reglas (Python compara; el pedido no la dice). Un valor responde al pedido de su métrica con el mismo
    período o, si no hay uno igual, al único cuyo período (las filas del encabezado unidas, «2.018 12 meses»)
    contiene sus palabras («2.018»); si están en más de un período pedido («12 meses»), a ninguno. Un período
    igual gana aunque esté contenido en otro («1T 2023» y «1T 2023 (Últ.12 meses)»).
  - `null_confirmado` y `llm_agotado` de un `null` no dejan dato en la extracción: quedan en `propuesta_llm`. Los
    de un dato entero (`metrics.<id>`, `ratings`, `factores`) dejan además en la base una fila con sus columnas
    de datos vacías (`ruta` `null:<campo>`), que va a revisión.
- **Persistencia:** cada propuesta va a `propuesta_llm` con su clave de pedido, huella, versión, hash del perfil,
  origen, marca, los datos elegidos, las lecturas crudas, el motivo si se agotó, tokens, costo, duración y run.
  `completar` aplica la última propuesta de cada pedido cuya huella sigue siendo la del pedido actual (de
  cualquier versión) sin llamar al LLM: después de reextraer, lo del LLM vuelve con `completar`, con UUID
  nuevos (las revisiones se hacen de nuevo). `extraer` y `cargar` no las aplican.
  Un `llm_agotado` en el que el proveedor no respondió (límite, conexión, rechazo) no cuenta como respondido:
  `completar` lo vuelve a pedir, y no reemplaza la propuesta anterior del pedido. Las lecturas votan por dato
  (indicador y período tal como figura, o instrumento y nota): si difieren en lo que completa el LLM (cierre,
  tipo de período, moneda, tipo de instrumento, alcance), gana lo más repetido y no se duplica el dato. Si
  `cargar` encuentra un `runs/<run_id>/reglas/` de un esquema anterior, carga la predicción guardada y el evento
  lo dice. Cada grupo se guarda al terminar: si falla uno posterior del mismo informe, lo ya pagado queda; si
  falla una lectura del grupo, el grupo se vuelve a pedir, pero lo que costaron las otras queda en el registro
  y en el tope.
- **Concurrencia:** hasta `concurrencia` lecturas en vuelo a la vez, entre todos los informes (no cambia la
  versión). Solo las llamadas corren en hilos; la base, el registro y los archivos, en el hilo principal. Los
  informes se preparan en orden, sus grupos se lanzan mientras haya lugar y se solapan: la etapa `completado`
  de cada uno mide su latencia, y en una corrida concurrente la suma de las etapas pasa el tiempo de reloj
  (`started_at` y `finished_at` de `runs/<run_id>/meta.json`). Con `concurrencia: 1`, grupo por grupo e informe por informe.
- **Tope:** USD 5 por corrida en el YAML. `--tope-usd N` reemplaza el valor y `--sin-tope` deja `tope_usd: null` en el registro de la carga inicial. Antes de lanzar cada grupo se mira lo gastado, con lo de las lecturas ya
  terminadas. Un grupo y las lecturas en vuelo pueden superar el umbral. Si falta el costo de una respuesta y
  tampoco se puede calcular, el gasto total queda en null. Con presupuesto, esa condición también corta el lote.
  `runs/<run_id>/meta.json` lista los informes que quedaron sin preguntar y la corrida siguiente sigue desde ahí.
- **Registro:** un evento `llm` por llamada con el tipo de pedido (`tipo`), el modelo pedido y el que respondió, la
  versión del prompt usado (`prompt`), tokens, costo, duración y los reintentos por límite y por conexión
  (`reintentos_limite`, `reintentos_conexion`), sin el texto del informe; `runs/<run_id>/meta.json` con las versiones
  (`version`, `version_factores`, `prompt`, `prompt_factores`), el hash de cada perfil, el gasto y el tope;
  `completado/<doc_id>.json` con ambas versiones, los pedidos, la marca vigente de cada uno, las propuestas nuevas con
  sus lecturas, el origen de cada dato que tocó el LLM y, en `sin_pedido`, lo que el LLM respondió que no corresponde
  a ningún pedido de su grupo (con la lectura y el intento: no cuenta para nada, sirve para ver por qué un pedido se
  agotó). En el servidor, `tareas` completa las extracciones pendientes de todas las particiones. Al terminar los pedidos de una extracción registra su identificador en `catalogo.completado_id`, también si las reglas no generaron pedidos. Una falla del proveedor o el tope dejan el informe pendiente.
- **Factores cualitativos** (`completado/factores.py`, `completado/prompt_factores.md`):
  - un pedido por informe con extracción (`origen = "null"`, `tipo = "factores"`, `campo = "factores"`, clave
    `null|factores|factores||`), leído `lecturas` veces (3, semilla `seed + i`), con prompt y versión propios
    (`prompt_factores <versión>`): cambiar `completado/prompt_factores.md` re-pregunta solo factores y cambiar
    `completado/prompt.md`, solo métricas/notas/atributos/informe;
  - entrada: los fragmentos de `base.fragmentos.armar` en categoría `fundamentos` o `sensibilidad`, en orden de lectura,
    enteros y sin tope (sin tablas, furniture ni glosario); cada sección abre con `### <título>` (o `### <categoría>`)
    solo cuando cambia respecto al fragmento anterior, y cada ítem en su propio párrafo separado por una línea en blanco.
    Un ítem sin página no entra (no se podría ubicar su cita). Sin ítems en esas dos categorías, o sin extracción
    (otra calificadora), no hay pedido ni llamada;
  - esquema (`completado/esquema.py`, `Factores`): estricto, solo `tipo`, `categoria` (de `catalog.FACTOR_CATEGORIES`),
    `polaridad`, `enunciado` y `cita`; sin números, confianza, página, `bloque_ref` ni `bbox`;
  - verificación: cada cita (3 a 400 caracteres) se busca literal (`numbers.esta`, sin mayúsculas ni tildes) en los
    ítems de la entrada; página, `bloque_ref` y `bbox` salen del único ítem que la contiene o, si son varios, del
    único que empieza con ella (sin contar viñetas), nunca del LLM; si no hay uno solo, no verifica («está en más
    de un párrafo de la entrada»). Python
    pone `origin = "inferred"`, `metodo_extraccion = "llm"` y `revision.estado = "pendiente"`. Lo que no verifica
    reintenta una vez con los errores (campo y motivo de cada error del contrato). La corrección devuelve la lista
    entera: lo ya verificado en el primer intento se conserva si ningún verificado de la corrección cita lo mismo
    (mismo `bloque_ref` y citas solapadas, sea cual sea el tipo), y lo que no verificó se reemplaza por la
    corrección; solo si la corrección vino vacía queda en las lecturas crudas con `verificada: false` y su motivo
    (la lectura no cuenta como «sin factores»);
  - emparejamiento: dentro de una lectura, un factor que cita lo mismo que uno anterior se descarta (queda el
    primero). Entre las lecturas verificadas (conservando el índice original), dos factores del mismo tipo y
    `bloque_ref` se emparejan si sus citas se solapan en el texto plano del ítem (se une al grupo sin esa lectura con
    mayor solapamiento contra sus citas). Categoría y polaridad salen por mayoría sin empate (3-0, 2-1 o lectura única);
    ante un empate sin mayoría (1-1-1 o 1-1), ese campo queda `null` y suma `empate_categoria` y/o `empate_polaridad`
    en `revision.senales`, para que entre a `pendiente` y HITL lo muestre `(sin especificar)` sin sesgo de anclaje;
    la revisión no lo confirma ni lo corrige sin completar categoría y polaridad.
    Enunciado y cita salen de la primera lectura que coincide con los campos decididos;
  - persistencia y marcas: `llm_propuesta_verificada` si sale al menos un factor, `null_confirmado` si las 3 lecturas
    devuelven lista vacía sin fallas ni motivos, y si no `llm_agotado`. En `propuesta_llm.datos` va
    `[{"factor": <QualitativeFactor>, "lecturas": [{"lectura": i, "category": …, "polarity": …, "quote": …}]}]`, y
    `completar` los reaplica sin llamar al LLM.
- **Medición:** EXP-004b (`reports/experimentos/exp-004b_completado-llm/README.md`: costo, tiempo y aporte por método y
  origen en el piloto de 305 informes) y EXP-005 (`reports/experimentos/exp-005_factores/README.md`: F1 de factores,
  exactitud de categoría y polaridad, coincidencia entre las tres lecturas, empates, costo y duración sobre los mismos
  305 informes).

## Sistema: evaluación

```
oversaight evaluar --run <run_id> [--split dev|test|all]
    → ground truth del sistema (data/sistema/ground_truth/, fuera de git, del Drive del grupo: gt_informes, gt_observaciones, gt_ratings,
      gt_factores): los 250 de `dev` del piloto de D01b más los de FIX y Moody's de los 126 que no estaban
      (9 de `dev` y los 46 de `test`)
    → cruce por sha256 con la tabla catalogo en SQLite: doc_id del sistema y split (una fila
      fuera del catálogo hace fallar a evaluar)
    → runs/<run_id>/predictions/, confianza/, eventos.jsonl y, de `completar`, completado/
    → runs/<run_id>/evaluacion/reporte.md, resultado.json y (solo `dev`) etiquetas.jsonl
```

Sin red ni LLM. La referencia es siempre el ground truth. Solo `evaluacion/` lo lee dentro del sistema, y lee
solo el del sistema (`data/experimentos/ground_truth/` es de experimentos).
- **Qué se mide:** todo lo que anota el ground truth salvo los eventos, aunque el sistema todavía no lo extraiga:
  los 14 indicadores, `anualizado`, las notas y sus cinco atributos, los datos del informe (emisor, calificadora,
  fecha y tipo) y los factores con categoría y polaridad. Las alertas no se miden.
- **Lo pedido es estándar:** la misma lista para todos los informes. El `alcance_*` solo puede ser `*` o vacío y
  no recorta: lo extraído donde el informe no publica es inexistente. Una lista de ids u objetos hace fallar a
  `evaluar` con el informe. Los informes de una calificadora sin perfil (UNTREF) no entran y se cuentan aparte,
  por partición.
- Lo extraído sobre una celda `NA` o `-` del ground truth, o en USD, no suma ni resta; lo que está en USD se
  cuenta como no puntuado.
- **Métricas:**
  - Los derivados (`origin = "derived"`) quedan fuera del emparejamiento, precisión, recall, F1, `por_estado`, `metodos` y `no_puntuadas_usd`; `evaluacion.derivados` los contrasta aparte contra las fórmulas de `ratios/` aplicadas a las celdas anotadas de su columna (tolerancia `0,01`, respetando `--split`) y reporta `total`, `coinciden`, `difieren` y `sin_referencia`.
  - La clave es indicador, cierre, meses y tipo.
  - El valor se compara dentro de media unidad del último decimal anotado (`valor`, o la lectura de
    `valor_literal`). La escala cuenta solo en los montos.
  - Errores: `faltante` (anotado sin extraer, o `null`); `valor`; `escala` (mismo valor, otra escala); `periodo`
    (mismo indicador y valor en una celda libre de otro período: un solo error); `inexistente`; `duplicado` (la
    misma clave dos veces).
  - La clave exacta va primero: si existe la celda anotada, otro valor es `valor` aunque ese valor figure en
    otro período. Una columna corrida un año da `valor` en las celdas que se superponen.
- **Notas:** el par exige el mismo tipo (`EMISOR_LP`→`issuer_long_term`, `EMISOR_CP`→`issuer_short_term`,
  `INSTRUMENTO_DEUDA`→`debt_instrument`, `ACCIONES`→`equity`, `OTRO`→`other`) y un ámbito compatible
  (`local`→`local`, `extranjera`→`foreign`; `unspecified`/`no_declarado` va con cualquiera, también en el
  alcance `objeto:ámbito`). Se emparejan por parecido de las palabras del instrumento, y
  acierta si la nota coincide sin espacios ni mayúsculas. La exactitud del ámbito se informa aparte.
- **Atributos** (sobre un dato ya emparejado; un faltante no suma faltantes a sus atributos): con valor anotado,
  acierto, `valor` o `faltante` (`null`); vacío en el ground truth y con valor extraído, `inexistente`.
  - `anualizado`, en las celdas `PARCIAL` acertadas.
  - De nota: `perspectiva`, `rating_watch`, `accion` (`affirmed`→`MANTIENE`, `assigned`→`ASIGNA`,
    `upgraded`→`SUBE`, `downgraded`→`BAJA`, `withdrawn`→`RETIRA`; `not_stated` es `null`, faltante, y la anotada
    `INDETERMINADA` también es `null`: con `not_stated` no cuenta y con una acción es `inexistente`),
    `rating_anterior` (como la nota) y `perspectiva_anterior`, sobre cada par aunque la nota no coincida.
- **Factores:** la regla de experimentos (`match_factors`): misma clase (`rating_driver`→`factor_calificacion`,
  `upgrade_trigger`→`condicion_suba`, `downgrade_trigger`→`condicion_baja`) y la cita dentro de la `region` del
  factor anotado (70 % de sus palabras o la frase inicial). Varias citas en el mismo factor cuentan todas como
  correctas y el factor una vez como encontrado (con la procedencia de la primera predicción que lo respalda, para
  que cuente en «Por método»). `categoria` y `polaridad` se puntúan en cada cita respaldada (`null` cuenta como
  faltante). Al cargar `data/sistema/ground_truth/gt_factores.csv`, cada fila (salvo las de `holdout`, que no se
  leen) se valida y cualquier error hace fallar a `evaluar` con `gt_factores.csv:<línea>: <motivo>`: `doc_id`
  presente en `data/sistema/ground_truth/gt_informes.csv`,
  `clase` en `{factor_calificacion, condicion_suba, condicion_baja}`, `categoria` en `catalog.FACTOR_CATEGORIES`,
  `polaridad` en `{positiva, negativa, mixta}` (con `condicion_suba` siempre `positiva` y `condicion_baja` siempre
  `negativa`), `pagina` entero ≥ 1, y `cita` y `region` no vacías.
  - **Criterio de anotación del ground truth de factores (guía `0.4-sistema`):** en FIX, cada párrafo con rótulo de
    «Factores relevantes de la calificación» es un `factor_calificacion` (uno por rótulo) y cada condición de
    «Sensibilidad de la calificación» es `condicion_suba` o `condicion_baja` (uno por oración o viñeta). En Moody's,
    cada viñeta de «Fortalezas» y «Debilidades crediticias» es un `factor_calificacion`, y cada condición de «Factores
    que pueden generar una mejora / un deterioro» es `condicion_suba` o `condicion_baja`. No son factores el «RESUMEN»
    de Moody's ni la prosa de «Fundamentos de las calificaciones». Un factor que el sistema ubica en otra sección se
    anota igual porque el ground truth describe el PDF. `polaridad` es `mixta` si el propio factor marca un límite;
    `categoria` usa las 8 de `catalog.FACTOR_CATEGORIES` (si combina varias, la del umbral cuantitativo o la primera
    mencionada; los párrafos de acción van en `otro`); `cita` es la frase inicial literal (en FIX, el rótulo sin `:`);
    `region` es el párrafo entero literal; `pagina` es donde empieza el factor.
- **Datos del informe:** emisor y tipo se comparan sin mayúsculas ni acentos; calificadora y fecha, iguales.
- **Resultado:**
  - Por variable y por grupo (montos, ratios en %, ratios en veces, atributo de celda, notas, atributos de nota,
    datos del informe, factores, atributos de factor): encontrados bien (aciertos / anotados), correctos
    (aciertos / extraídos), F1 y errores por tipo. Sin datos, `null`.
  - Totales de `dev`, `test` y todos, con el `split` del catálogo, que es por emisor. Los grupos `holdout` y `produccion` no cuentan en
    ningún número. Los totales por grupo no dependen de `--split`; `--split` elige los informes de todo lo
    demás: tabla por variable, informes, sin predicción, USD sin puntuar, `pendiente` puntuados, correctos por
    estado, ámbito de notas, calificadoras sin perfil y costos. La lista de errores es siempre solo de `dev`: del
    benchmark (`test`) se mira solo el número.
  - Correctos por `revision.estado` de lo extraído (`automatico`, `pendiente`), por grupo, sin umbrales.
  - Un informe anotado sin predicción cuenta todo como faltante.
  - Costos por informe y por corrida: suma de `duracion_ms`, `tokens_entrada`, `tokens_salida` y `costo_usd` de
    `eventos.jsonl`, solo de los informes evaluados (nunca del `holdout`). La duración suma solo las etapas (una
    llamada `llm` ya está dentro de la etapa de su informe). Las etapas simultáneas pueden sumar más que el reloj.
    Un campo que ningún evento trae es `null`. Con datos y
    ningún acierto, F1 es 0.
  - Por método (`regla` o `llm`; una incidencia confirmada por el LLM sigue siendo `regla`; de los datos del
    informe, solo el campo que completó el LLM, por ejemplo `report.issuer_name`, cuenta como suyo) y, de lo del LLM,
    por origen del pedido (`null`, `incidencia`) y por calificadora: extraídos, correctos y su precisión, aciertos y el recall que suman sobre todo lo anotado;
    las métricas de las reglas con incidencia, separadas en las que el LLM les completó la clave (`completadas`) y las demás;
    los atributos de nota que el LLM verificó y no se aplican (`sin_aplicar`), como si se aplicaran: recall de hoy, recall
    aplicándolos y precisión de lo propuesto; de `completado/<doc_id>.json`, cuántos pedidos quedaron con cada marca,
    por origen; y, únicamente en `dev` (nunca `test` ni `holdout`), `runs/<run_id>/evaluacion/etiquetas.jsonl` por ítem principal más la sección «¿Las señales sirven?» en `runs/<run_id>/evaluacion/reporte.md` (acierto con y sin señal, y `cerrado_candidato` por calificadora, tipo y origen con cota superior al 95 % y si habilitaría el gate).

## Texto narrativo

El texto narrativo es lo que el informe dice en prosa: fundamentos, perfil del negocio, sensibilidad, riesgos,
glosario. Lo usan la búsqueda (`base.leer.buscar`) y la extracción de factores cualitativos con LLM. Esta sección
es el único lugar con el recorrido completo, de punta a punta; los demás documentos enlazan acá.

### Recorrido

```
PDF
 → Docling (oversaight ingestar)        ítems de texto con etiqueta, capa, página, caja y orden de lectura
 → tipografía (PyMuPDF, misma etapa)    tipografia.json: nivel de cada título, títulos partidos, rótulos
 → documento.leer                       aplica tipografia.json: cada Item trae su nivel y su rótulo
 → base.fragmentos (oversaight extraer o cargar)
                                        fragmentos por sección: títulos falsos, columna, padre, rótulo,
                                        descargo, texto anterior al primer título, MAXIMO
 → categoría (config/sistema/secciones.yaml)
                                        reglas por título, herencia del padre, texto fijo
 → base: tablas fragmento y fragmento_fts   búsqueda FTS5; buscar saltea el texto fijo
```

1. **Docling** convierte el PDF (sección «Sistema: ingesta con Docling»). Cada ítem trae su etiqueta
   (`section_header`, `text`, `list_item`, `footnote`, `caption`…), su capa (`body`, o `furniture` para
   encabezados y pies de página), su página, su caja y su orden de lectura. Docling marca todos los títulos en
   nivel 1, corta en dos un título largo y deja el rótulo en negrita pegado a su párrafo.
2. **Tipografía.** La etapa `tipografia` de `oversaight ingestar` (`ingesta.tipografia`) lee con PyMuPDF los
   tramos del PDF que caen en la caja de cada ítem de la capa body y deja tipografia.json al lado de
   docling.json (versión 2). La letra de un título es su tamaño, su negrita y su color dominantes, votados por
   caracteres. Un color es «en color» si sus canales RGB difieren en 64 o más (0-255); si no, es gris o negro.
   - **Nivel:** si el informe tiene algún título en color (FIX, rojo; Moody's, azul), un título gris o negro es
     subsección (nivel 2), salvo que su tamaño sea mayor o igual al del título en color más grande: ese queda en
     nivel 1. Así «RESUMEN», en negro de 12 pt en la portada de Moody's, es sección. Un informe sin títulos en
     color queda en un solo nivel. Una página con OCR no tiene capa de texto: PyMuPDF no da tramos, así que sus
     títulos quedan en nivel 1 y no hay rótulos ni títulos partidos en ella.
   - **Título partido:** dos títulos seguidos de la misma página, con la misma letra y franjas horizontales que
     se superponen, uno justo debajo del otro
     (a no más de un renglón), en el mismo bloque de texto de PyMuPDF, con la segunda línea no más ancha que la
     primera y la primera larga (20 veces el tamaño de la letra, unas 40 letras), son un solo título: la segunda
     línea se suma a la primera.
   - **Rótulo:** el comienzo en negrita de un párrafo, si termina en «:» y no es todo el párrafo («Sólido perfil
     operativo:»). Se cuenta en caracteres sin espacios y en NFKC, así una ligadura del PDF («ﬁ») vale lo mismo
     que las dos letras de Docling.
   - Si PyMuPDF no abre el PDF, queda un evento `error` de la etapa `tipografia` en `runs/<run_id>/eventos.jsonl`
     y el informe sigue sin tipografía: no cuenta como fallido (`ingestar` termina con 0 si no hubo otros
     errores), sus títulos quedan en un solo nivel, sin padre, sin rótulos y sin unir. Como no queda
     tipografia.json, la próxima `ingestar` lo reintenta. En un informe ya extraído, los fragmentos se
     actualizan con `extraer --force`.
3. **Lectura.** `documento.leer` aplica tipografia.json en el formato de Docling (el `level` de cada título,
   el título partido unido en su primera línea, el rótulo en un `InlineGroup`) y da cada ítem con su `nivel` y
   su `rotulo`, que también sigue en el texto.
4. **Fragmentos.** `base.fragmentos.armar` recorre los ítems de la capa body en orden de lectura, sin tablas,
   pies de tabla (`caption`) ni furniture (las tablas las leen las reglas de extracción como datos, y
   encabezados y pies de página se repiten en cada página):
   - un título abre una sección, salvo que sea **falso** (paso 2 de «Categorías de sección»): el texto del título no se guarda y lo
     que le sigue queda en la sección anterior;
   - cada texto va bajo el último título de su **columna** (página actual o anterior, franja horizontal
     superpuesta): la barra lateral de la portada no se queda con la columna principal;
   - un título de nivel 2 es **subsección** de la última sección de nivel 1 de su franja, que queda en
     `seccion_padre`;
   - un párrafo con **rótulo** abre un fragmento propio, con el rótulo en `rotulo`;
   - desde el texto que abre el **descargo** legal hasta el próximo título real no se guarda nada;
   - el **texto anterior al primer título real** queda sin sección (`seccion` vacía);
   - los ítems de una sección se juntan hasta `MAXIMO` (2000) caracteres; una sección más larga se parte entre
     ítems (un ítem solo más largo queda entero), y la continuación no lleva rótulo.
5. **Categoría** (`config/sistema/secciones.yaml`, «Categorías de sección», abajo): la de la primera regla que
   reconoce el título; una subsección sin regla, o cuya sección es texto fijo, toma la de su sección. El texto
   anterior al primer título toma la que declara su calificadora en `sin_titulo`. Un fragmento cuyo rótulo
   reconoce una regla toma la de esa regla.
6. **Base.** Cada fragmento va a la tabla `fragmento` (sección, sección padre, rótulo, categoría, páginas,
   `bloque_ref` de sus ítems y texto) y a `fragmento_fts` (FTS5, sin acentos); se arman también para un informe
   pendiente, y `extraer` los reemplaza. `base.leer.buscar` devuelve fragmentos del emisor según el catálogo
   (también de un informe cuyos datos esperan con `informe_pendiente`: el catálogo manda), filtra por categoría
   y, sin categoría, saltea el texto fijo (`metodologia_glosario` y `administrativo`). Columnas: `backend/src/oversaight/base/README.md`.

### Ejemplos

- **CRESUD-FIX-20240105 (FIX).** Las secciones van en rojo de 13 pt y las subsecciones en gris. En la página 1,
  «Factores relevantes de la calificación» (`fundamentos`) trae un fragmento por factor, cada uno con su rótulo
  («Diversificado portafolio de activos:»). En la página 4, «Rentabilidad» va en gris debajo de «Perfil
  Financiero» en rojo: es subsección, queda con `seccion_padre` «Perfil Financiero», y como una regex de la
  categoría `rentabilidad_flujos` (`rentabilidad`) reconoce su título, esa es su categoría (la regla propia gana
  a la herencia del padre, que también sería `rentabilidad_flujos`). «Posición competitiva › Administración y Calidad de
  Accionistas» sale igual que en el PDF (ahí «Posición competitiva» va en rojo, como una sección) y queda en
  `gobierno_corporativo`. El glosario (`metodologia_glosario`) y el dictamen (`calificaciones`) cierran el
  informe; en el dictamen, la definición de cada nota (rótulo «Categoría AA(arg):») va a
  `metodologia_glosario`. El descargo no se guarda.
- **TECNOMYL-ML-20220719 (Moody's, portada anterior a 2024-H2).** La página 1 empieza con la fecha y la nota
  «(*) Calificaciones de Riesgo asignadas por Moody's Local AR…» sin ningún título antes: es texto anterior al
  primer título y queda en `administrativo` (el `sin_titulo` de Moody's). Siguen CONTACTOS y SERVICIO AL CLIENTE
  (`administrativo`), el nombre del emisor sobre la caja de indicadores («Tecnomyl S.A.», `anexo_financiero`) y,
  en la página 2, «Resumen» (`fundamentos`). Las fortalezas, debilidades y la metodología siguen como secciones
  propias.
- **VISTA-ML-20260430 (Moody's, portada desde 2024-H2).** La barra lateral trae «INFORME DE CALIFICACIÓN» en
  azul y, debajo, «CALIFICACIONES ACTUALES (*)», CONTACTOS y SERVICIO AL CLIENTE. «CALIFICACIONES ACTUALES (*)» es
  subsección de un título de texto fijo, así que queda en `administrativo` aunque la regla de `calificaciones` la
  reconozca: la tabla de notas ya la leen las reglas de extracción y `buscar` la saltea. «RESUMEN» va en negro
  de 12 pt, el tamaño del título azul más grande: es sección (`fundamentos`). Desde 2026 Moody's abre cada factor
  del resumen con un rótulo en negrita («Sólida posición competitiva…:», «Diversificación de operaciones
  moderada…:», que en el PDF lleva la ligadura «ﬁ»); cada uno es un fragmento con su rótulo. En el glosario
  técnico, cada término («CAPEX:», «Upstream:») también es un fragmento con rótulo, en `metodologia_glosario`.

### Cifras

Sobre los 2258 informes de `dev` y `test` del catálogo (el `holdout` no se mide; corrida
`20261129-124648-extraccion-98058a`, y la base actual da lo mismo): 56871 fragmentos.
- Texto en `otra`: FIX 0,17 % y Moody's 0,53 % (sobre los 2115 informes de entonces: antes de la tipografía,
  2,15 % y 0,85 %; antes de D07d, 0,23 % y 1,07 %). Lo que queda en Moody's son sobre todo fideicomisos, que la
  taxonomía no cubre.
- Portada de Moody's: la portada vieja deja un fragmento sin título en cada uno de 336 informes; 319 quedan en
  `administrativo` y los 17 de informes sin extracción, en `otra`. Los 657 fragmentos que cuelgan de «INFORME DE
  CALIFICACIÓN» (portada nueva) quedan todos en `administrativo`.
- Títulos partidos unidos: 17 en 17 informes (7 de `dev` y 10 de `test`; uno falso, ver abajo; los de `test` no
  se revisan).
- Rótulos: 9265 en FIX y 506 en Moody's.

### Decisiones

El porqué de cada regla (qué se eligió, qué se descartó, con qué evidencia y cuándo revisarla) está en
[`backend/src/oversaight/ingesta/README.md`](backend/src/oversaight/ingesta/README.md), «Decisiones», junto con cómo
medir un cambio. Las de más peso: el texto fijo se guarda y `buscar` lo saltea; el descargo no se guarda; la
jerarquía de Docling se descartó por la tipografía con PyMuPDF; la regla de nivel es genérica; se guardan todos los
rótulos; el texto anterior al primer título toma una categoría por calificadora.

### Lo que se sabe que queda mal

- Oraciones que Docling toma por título («AA-(arg) /Estable», «Asimismo, se confirmó la Perspectiva Estable.»):
  quedan como subsección con la categoría correcta de su padre, pero con ese texto en `seccion` (D07d).
- SION-ML-20230505: un párrafo con la descripción del negocio queda en el texto anterior al primer título, en
  `administrativo` (Docling no marcó «Sion S.A. Principales Indicadores» como título) (D07d).
- Moody's sin extracción (17 de los 336 informes de `dev` y `test` con portada vieja): sin calificadora, su texto anterior al
  primer título queda en `otra` (`docs/abierto.md`).
- La barra lateral de Moody's: el orden de lectura reparte los teléfonos de los analistas entre CONTACTOS y
  CALIFICACIONES ACTUALES (todo texto fijo), y en SION-ML-20260115 notas al pie de la columna principal caen en
  SERVICIO AL CLIENTE (D07d, fuera de alcance).
- Un título partido cuya primera línea no es el ítem anterior (Docling la puso en otro lugar del orden de
  lectura, o tomó el final de un párrafo como título) no se une (D07d).
- Un título partido falso: en ALUAR-FIX-20221005, «EMISOR: …» y «FECHA DEL CONSEJO: …» se unen (el informe no
  tiene fragmentos, así que no cambia nada) (D07d).
- La portada de transición de Moody's (NEWSAN-ML-20240125): «Informe revisión completo › CALIFICACIONES
  ANTERIORES (*)» queda en `calificaciones`, no en `administrativo`, porque su padre no es texto fijo (D07d).
- Los fideicomisos de Moody's (estructura, activos, cartera) quedan en su mayoría en `otra` (D07d).
- En AESA-FIX-20240606 queda texto de portada pegado al final de los factores (D07d).
- Docling deja algunos textos como hijos de una figura y no se leen; tres informes tienen texto ilegible de
  Docling; en «Analistas» de FIX aparece texto oculto del PDF (`docs/abierto.md`).
- Hay dos niveles de títulos (sección › subsección), no más.

### Categorías de sección

Cada fragmento lleva una categoría, igual para todas las calificadoras. La lista es cerrada y salió de recorrer los
1922 informes de FIX y Moody's que tenía el catálogo en D07b. Las temáticas usan los nombres de `catalog.FACTOR_CATEGORIES` donde el
tema coincide; el resto son bloques del informe.

| Grupo      | Categoría                      | Qué cubre                                                                                      |
|------------|--------------------------------|------------------------------------------------------------------------------------------------|
| Temática   | `soporte_accionista`           | soporte del grupo o del accionista, sponsors                                                   |
|            | `posicion_competitiva`         | perfil del negocio, posición competitiva, escala, segmentos, operaciones, clientes, producción |
|            | `riesgo_regulatorio_sectorial` | riesgo y estabilidad del sector, marco regulatorio, tarifas, concesiones                       |
|            | `rentabilidad_flujos`          | rentabilidad, flujo de fondos, costos, inversiones de capital                                  |
|            | `endeudamiento_liquidez`       | liquidez, estructura de capital, deuda, fondeo, apalancamiento, política financiera            |
|            | `entorno_macro`                | contexto macroeconómico                                                                        |
|            | `gobierno_corporativo`         | administración y accionistas, estructura societaria, dividendos, estrategia                    |
| Bloque     | `fundamentos`                  | factores relevantes (FIX); resumen, fortalezas y debilidades crediticias (Moody's)             |
|            | `sensibilidad`                 | qué podría subir o bajar la calificación                                                       |
|            | `riesgos`                      | factores de riesgo de la compañía o del proyecto                                               |
|            | `esg`                          | factores ESG, ambientales y sociales; «Gobierno corporativo» de Moody's                        |
|            | `instrumentos`                 | características de los instrumentos, obligaciones negociables, acciones                        |
|            | `calificaciones`               | dictamen y tablas de calificaciones, con sus notas                                             |
|            | `anexo_financiero`             | resumen financiero, información contable, principales indicadores                              |
| Texto fijo | `metodologia_glosario`         | metodología, criterios, glosario, información considerada, definiciones, fuentes               |
|            | `administrativo`               | analistas, contactos, servicio al cliente, informes relacionados, portada                      |
| Sin regla  | `otra`                         | lo que ninguna regla reconoce (no es texto fijo: `buscar` no la saltea)                        |

Cómo se asigna (`base.fragmentos` con las reglas de `secciones`):
1. El título se normaliza (minúsculas, sin tildes, sin paréntesis, sin la numeración de un anexo ni la puntuación
   final) y se le quitan los prefijos («Principales aspectos crediticios», «Análisis de los factores estándares…»);
   un título que es solo un prefijo queda entero.
2. Un título falso no abre sección: su propio texto no se guarda y el texto que le sigue queda en la anterior. Lo es si una regex de `falsos` lo reconoce
   (encabezados como «Finanzas Corporativas» o «Argentina», oraciones como «La Perspectiva es Estable.», gráficos,
   celdas, fechas, correos), si queda vacío, si es el comienzo de un encabezado o pie del mismo informe, o si se
   repite en 3 páginas o más.
3. Cada texto va bajo el último título de su página o de la anterior cuya franja horizontal se superpone con la
   suya: la barra lateral de la portada no se queda con el texto de la columna principal. Si ninguno se superpone,
   o falta la caja, va bajo el último título.
4. La categoría es la de la primera regla que reconoce el título, primero las de la calificadora y después las
   comunes; si ninguna, `otra`. La calificadora es la de la extracción: las de fuera de alcance, y un informe
   sin extracción, usan solo las comunes.
5. El descargo legal no se guarda: va desde el texto (párrafo, ítem de lista o nota) que abre una regex de
   `descargo` hasta el próximo título real; un título falso no lo corta.
6. Jerarquía (de la tipografía): un título real de nivel 2 es subsección del último título real de nivel 1 de su
   franja horizontal (si no hay ninguno en su franja, no tiene padre), que queda en `seccion_padre`; si ninguna regla reconoce la subsección, toma la categoría de su sección
   («Perfil del Negocio › Segmento Ganadero» queda en `posicion_competitiva`), y si su sección es texto fijo,
   también aunque una regla la reconozca («INFORME DE CALIFICACIÓN › CALIFICACIONES ACTUALES (*)» queda en
   `administrativo`). Sin tipografía, todo en nivel 1.
7. Un párrafo con rótulo abre un fragmento nuevo con ese `rotulo`; el rótulo sigue en el texto y los párrafos
   que siguen en la misma sección van en ese fragmento. Si una regla reconoce el rótulo (`rotulos`), el
   fragmento toma su categoría en vez de la de la sección: en FIX, solo dentro del anexo del dictamen o de una de sus subsecciones, las definiciones de las notas
   («Categoría A(arg):», «A1(arg):», «Rating Watch:») van a `metodologia_glosario`.
8. El texto anterior al primer título real toma la categoría `sin_titulo` de su calificadora: `fundamentos` en
   FIX y `administrativo` en Moody's; sin declaración o sin calificadora, `otra`.

## Sistema: flujo en vivo de un informe

```
oversaight flujo (--url <presentación de la CNV> | --doc <doc_id>)
    → candado de runs/flujo.lock (del sistema operativo): con otro flujo corriendo, sale con 1 sin tocar la base
    → corrida propia runs/<run_id>-flujo-…/eventos.jsonl con inicio y fin (o error) de cada paso y su duración:
      descarga  --url: busca la presentación en la búsqueda global de 30 días y la baja (Catalogo.guardar);
                --doc: el informe tiene que estar en el catálogo
      ingesta → extraccion → llm → monitoreo: las funciones de ingestar, extraer, completar y monitorear
      para ese informe, cada una con su propia corrida; sin --force (no reextrae)
    → un paso que falla frena los siguientes y la corrida cierra `cortada`
```

- **Web («En vivo»):** tres pestañas: «Informes nuevos», «Ejemplos para la demo» (los informes de
  `config/sistema/demo.yaml` que están en la base, una tarjeta por caso, baja, suba o muchos datos para revisar,
  con «Ejecutar de nuevo», que corre `flujo --doc`) y «Ejecución» (a la que se pasa sola al ejecutar). Nada
  se consulta al entrar: un círculo que respira invita a buscar. «Buscar informes nuevos» pide a la CNV (con un radar mientras
  responde) las presentaciones de los últimos 30 días que el catálogo de la base elegida no tiene, con el emisor,
  la nota y cuántas calificaciones trae cada una (de la misma búsqueda global, sin pedidos extra). Se muestran en
  una línea de tiempo por día que se dibuja al aparecer, con las tarjetas en cascada; la elegida va en un panel a la
  derecha. Junto a ellas, los informes de esos 30 días que ya están en el catálogo sin extraer («descargado, sin
  procesar»: la tarea diaria del servidor los baja antes de procesarlos), que corren con `flujo --doc`
  (`revision.sin_procesar`). Si no hay nuevas, los informes ya procesados. En Testing, solo esto último: la carpeta de PDF es
  compartida y un informe nuevo bajado ahí le faltaría a Producción. «Ejecutar» lanza `oversaight flujo`
  como subproceso con `OVERSAIGHT_BASE` de la base elegida (la clave del LLM llega por el entorno) y su salida a
  `runs/flujo-salida.log`. Mientras corre, la página se refresca cada 2 segundos: un stepper de los cinco pasos y
  una lista de tareas que se tilda (spinner en la que corre, duración, error con su mensaje) leídos de
  `eventos.jsonl`. Un flujo sin cierre y sin candado se muestra cortado. Al terminar, los datos del informe en la
  bandeja (sin los que la IA buscó y tampoco encontró) y su último monitoreo (`revision.ultimo_monitoreo`): si
  comparó notas, una tarjeta verde, roja o gris con la nota anterior → la nueva y la escalera de la escala
  (`escalas.tramo`), donde la marca va y viene en bucle de la anterior a la nueva; con las causas de una baja,
  «Ver el informe de la alerta» (abre en «Alertas» el informe del monitoreo como vista propia, con «Volver a
  Alertas»: el emisor, la tarjeta, el análisis de la IA como cita destacada y las causas en una línea numerada,
  cada una con su cita y la página del PDF; cada alerta de la lista también lo abre) y la ficha del emisor. Los pasos se nombran en gerundio y destacan
  la «✦ Inteligencia Artificial»; mientras corre el del LLM, rota entre validar, corregir y extraer.
- **Lo nuevo, como mensajes sin leer:** los informes de las ejecuciones del flujo de las últimas 24 horas. En
  «Alertas», sus alertas van arriba en «Nuevas» (marcadas hasta abrir el informe); en la «Bandeja», sus datos van
  en «Nuevos · <emisor>», debajo del filtro de motivos y filtrados por él (marcados hasta desplegarlos), y no
  se repiten abajo, en «Para revisar». La barra
  de páginas muestra un círculo azul con lo que falta abrir junto a «Bandeja» y «Alertas» (por CSS: el título
  no cambia, así un clic no rearma la navegación). La fila nueva va entera en celeste con «● NUEVO», también
  por CSS: su etiqueta no cambia al abrirla, porque si cambiara el desplegable se cerraría. Lo abierto se recuerda
  en la sesión; al volver a entrar, lo de esas 24 horas vuelve a ser nuevo. Cada alerta es una tarjeta entera
  que abre su informe, y las bajas que detectó el monitoreo entran también en «Últimos cambios de nota».
- **Servidor:** la web monta `data/` con escritura y recibe `OPENROUTER_API_KEY` (`compose.yaml`).

## Sistema: monitoreo y alertas (MVP)

Corre después de `extraer`, con el informe nuevo ya en la base. Por ahora, el único disparador es una baja de la
nota de emisor de largo plazo.

```
oversaight monitorear (--doc <doc_id> | --all | --pendientes) [--tope-usd N | --sin-tope]
    → busca el doc_id en el catálogo y, fuera de producción, rechaza los 39 holdout y los test
    → detección (código): nota issuer_long_term vigente del nuevo contra la del anterior
      (mismo CUIT y calificadora, por fecha_publicacion), por alcance de moneda, en notches de la escala vigente
    → sin downgrade: JSON con alerta: false y su motivo, sin llamar al LLM
    → con downgrade: grafo de LangGraph
        analista (ReAct) ⇄ tools: leer_informe, consultar_historial, cargar_skill, entregar_analisis
        → control (código): cita literal en su página y cifras con fuente; los errores vuelven una vez
    → runs/<run_id>/alertas/<doc_id>.json, eventos.jsonl y un run de MLflow en artifacts/mlflow/
    → la ejecución en la base (tablas monitoreo y monitoreo_causa); si falla, sale con 1:
      se recupera con `oversaight cargar --run <run_id>`, sin volver a llamar al LLM
```

- **Datos:** las variables (notas y métricas) son solo las vigentes, es decir aprobadas o confirmadas por una
  persona. Una métrica que calculó el programa (un ratio derivado) entra con `calculada: true`: el informe no la
  publica y su página y su cita son las de un operando. El texto parseado (documento.md del artefacto) entra
  siempre, aunque el informe esté pendiente. El
  analista lee el informe nuevo y sus 2 previos de la misma calificadora (`previos` en la configuración), y nada
  más: con otro `doc_id`, `leer_informe` devuelve un error.
- **Lote.** `--all` recorre por emisor y fecha las extracciones vigentes sin monitoreo. Con `--pendientes`,
  el servidor espera el completado del informe y de sus antecedentes. La carga local usa `--sin-tope`.
  En el servidor hay USD 5 por corrida, adicionales al completado. Si el presupuesto se agota durante un
  análisis, se registra el gasto y el próximo lote vuelve a empezar ese informe. Una revisión humana no
  cambia la extracción: cada lote repite en código la detección de las extracciones ya monitoreadas y vuelve a
  monitorear las que cambiaron de motivo, de informe anterior o de notas comparadas (aprobar la nota que se
  esperaba o corregir una aprobada). Sin cambios no escribe ni deja eventos. Con `--pendientes`,
  `runs/<run_id>/meta.json` lista en `esperando_antecedentes` los extraídos que esperan su completado o el de
  sus antecedentes.
- **El LLM no decide si hay alerta.** Solo explica las causas de una baja que ya detectó el código.
- **Motivos sin alerta** (para auditar): `sin_cambio`, `upgrade`, `sin_anterior`, `anterior_sin_nota_aprobada`,
  `nota_nueva_sin_aprobar` (la nota de emisor de largo plazo existe pero no está vigente), `sin_nota_de_emisor`
  (el informe no trae ninguna, en ningún estado), `nota_fuera_de_escala`, `sin_fecha`, `sin_cuit` y
  `sin_calificadora`. Lo que llevó al motivo se lee de los informes y sus notas en el JSON. Solo se monitorean
  notas vigentes: una baja escrita «a X desde Y» queda pendiente (`nota_con_desde`) y no se ve hasta que D01b la proponga y una persona la valide. El anterior es el
  último informe publicado del emisor y la calificadora, de cualquier estado. Si su nota no está vigente, no se
  busca una más vieja.
- **Control** (`monitoreo/control.py`): cada causa trae `doc_id`, página y cita. Pasa si la cita tiene al menos 4
  palabras y está literal en esa página del documento.md; antes de comparar se quitan los escapes de Docling
  (entidades HTML como `&amp;` o `&#124;` y la barra de `\_`), las marcas de Markdown y los
  espacios repetidos, y no se distinguen mayúsculas de minúsculas (los acentos sí cuentan). Una cita corta
  descarta solo su causa, no la entrega. Una causa repetida se acepta una vez, y `causas_propuestas` cuenta las
  distintas entre todas las rondas: lo ya propuesto (aceptado o descartado) que vuelve en un reintento no suma. Cada número del resumen tiene que figurar **entero**
  en una cita aceptada o en los datos aprobados (notas, notches, valores, períodos y año de publicación; nunca el
  CUIT, el `doc_id` ni la fecha entera). Una tool call con JSON inválido recibe un error, y un informe sin
  documento.md da un error al analista y queda en el evento `analisis` (`sin_texto`); a una tool call inválida
  sin id, que no admite respuesta de tool, el error le llega como mensaje. Los errores vuelven al analista
  `reintentos_control` veces (1). Lo que sigue fallando queda en `causas_descartadas` con su error, una entrada
  por rechazo con `ronda` e `id` «ronda-posición» (único en el JSON y el mismo en dos corridas iguales; una causa
  que se acepta corregida, mismo `doc_id` y enunciado, sale de ahí), y un
  resumen con cifras sin fuente se reemplaza por una plantilla (`resumen.origen: plantilla`).
- **El JSON** (`runs/<run_id>/alertas/<doc_id>.json`), haya alerta o no:
  - siempre: `doc_id`, `alerta`, `motivo`, `ejecutado_en` (inicio de la ejecución, ISO en segundos, UTC),
    `mlflow_run_id`, `duracion_s` (la ejecución entera, con la apertura del run de MLflow), `nuevo` y
    `previos` (cada uno con `doc_id`, calificadora, fecha, estado y `notas`; el nuevo, también con `cuit`),
    `modelo` y `versiones`;
  - `notas` de cada informe: sus notas vigentes de emisor de largo plazo, con `tipo_instrumento`,
    `alcance_moneda`, `instrumento`, `nota` y `perspectiva` (vacía si no tiene). Las del nuevo llevan `notches`
    contra la del anterior con el mismo tipo y alcance (positivo es baja; `null` sin par o fuera de escala). La
    página y la cita de cada nota están en la base, no en el JSON (el analista sí las ve en el prompt);
  - `modelo`: la configuración entera del agente, `endpoint` (`null` es el de OpenAI) y, con downgrade,
    `respondio`, los modelos que informó el proveedor;
  - con downgrade: `causas`, `causas_descartadas`, `causas_propuestas`, `rondas_de_control`, `resumen`
    (`texto`, `origen`, `descartado` y `cifras_sin_fuente`) y `uso` (llamadas, tokens de entrada, salida y caché,
    costo y `duracion_llm_s`). Con `causas` vacía, `rondas_de_control` 0 es que el analista no entregó; más, que
    el control rechazó todo.
- **Skills:** `backend/src/oversaight/monitoreo/skills/<nombre>/SKILL.md`, junto al código del agente, con
  frontmatter `name`, `description` y `version`: `analizar_causas` y `redactar_alerta`. El prompt de sistema
  (`monitoreo/prompt_sistema.md`, versionado) lista solo nombre y descripción, y el agente lee cada cuerpo con
  `cargar_skill`. Otro agente tendrá las suyas junto a su módulo.
- **Modelo fijo:** `config/sistema/agentes/monitoreo.yaml` fija openai/gpt-6-luna por OpenRouter, con
  temperatura 0, seed 1, 12 llamadas como tope y 1 reintento, para que las métricas de dos corridas sean
  comparables. `llm.py` arma el `ChatOpenAI` (LangChain), con la clave solo del entorno (`OPENROUTER_API_KEY`), y
  el costo sale de lo que informa OpenRouter o de `config/sistema/precios.yaml`. Una respuesta sin datos de uso da
  tokens y costo `null`, nunca cero, y el total del JSON queda `null` si a alguna llamada le falta. El evento `llm`
  (uno por llamada, el único lugar con el detalle de cada una) usa los campos numéricos que suma `evaluar`
  (`tokens_entrada`, `tokens_salida`, `costo_usd`) y trae también los tokens de caché, `duracion_ms` y
  `modelo_respondio`.
- **Trazas:** MLflow local (`artifacts/mlflow/mlflow.db`, fuera de git porque las trazas traen texto de los
  informes), con `mlflow.langchain.autolog()` y la telemetría apagada. Cada ejecución es un run del experimento
  `monitoreo`:
  - parámetros: `doc_id`, modelo y versiones;
  - métricas: `alerta`, notches, causas aceptadas y descartadas, llamadas, tokens, costo y latencia (la
    `duracion_s` del JSON);
  - artefacto: el JSON.

  La UI se abre con `uv run mlflow ui --backend-store-uri sqlite:///artifacts/mlflow/mlflow.db`.
- **En la base:** cada ejecución, con o sin alerta, queda en `monitoreo` (una fila nueva cada vez, de solo
  alta, ligada al informe por `doc_id`: sobrevive a `extraer --force`) y sus causas aceptadas y descartadas en
  `monitoreo_causa`. Guarda lo que sirve para evaluar y mostrar: motivo, las notas comparadas (`comparaciones`),
  resumen y su origen, rondas, costo, tokens y tiempos; el resto queda en el JSON. `v_ultimo_monitoreo` da la
  última ejecución de cada informe y calcula `alerta`; `v_alerta`, las que alertaron, una por informe. `cargar
  --run` rearma las filas desde los JSON de una corrida de `monitorear` y saltea lo que ya está; un JSON con el
  formato anterior a D0i no se carga. La página «Alertas y monitoreo» de la web las lee (`listar_alertas`, con el filtro del entorno). Detalle: `backend/src/oversaight/base/README.md`.
- **Por qué LangGraph:** el análisis es un bucle ReAct, que no tiene un orden fijo de tools, con un reintento
  condicionado por el control, y van a sumarse otros disparadores. La detección y el control quedan en código.
- **Fuera del MVP:**
  - otros disparadores (perspectiva, Rating Watch, ratios, reexpresión);
  - recalcular cuando se carga un informe en orden inverso;
  - un ground truth para medir el monitoreo.

## Sistema: revisión humana (HITL) e interfaz web

Corre sobre la base SQLite del sistema (`oversaight.revision`, capa 6) y la interfaz web en Streamlit
(`frontend/app.py`, extra opcional `ui`; tema «Índigo» en `.streamlit/config.toml`: fondo lavanda claro, acento
índigo, Inter; la barra superior azul noche, los espacios más compactos y las tarjetas propias en
`frontend/estilo.css`). Las tarjetas que Streamlit no dibuja como el diseño (el perfil, las novedades, la lista
de Estado, el encabezado del emisor, las pastillas, las notas y la historia de un dato) son HTML propio
(`frontend/componentes/tarjetas.py`), con el texto de la base escapado.

- **Ingreso y páginas:** al entrar, la web pide quién revisa (sin contraseña); ese nombre firma cada revisión.
  Después, cinco páginas en la barra superior: «En vivo» (la de inicio: el flujo de un informe, abajo), «Bandeja
  (N)» (con su total), «Emisores», «Alertas» y «Estado». La barra lateral tiene la tarjeta del revisor («Salir», desde qué hora
  revisa) y dos pestañas: «Novedades», las últimas corridas como avisos del color de cómo terminaron, y «Mi
  actividad», cuántas revisó en la sesión y las últimas (`revision.actividad`). La base es la de
  `OVERSAIGHT_BASE`. Las lecturas quedan en caché hasta 10 minutos; guardar una revisión vacía solo las que
  cambian con ella, y «Recargar la base» (en Estado) las vacía todas.
- **Buscador:** un campo con sugerencias debajo (al apretar Enter), en la bandeja (filtra) y en Emisores (abre
  la ficha). Solo dígitos y guiones es un CUIT, con o sin guiones; si no, parte del nombre del emisor sin
  tildes ni mayúsculas, o del `doc_id` de un informe (`revision.buscar`). Primero los emisores; sin holdout
  fuera de producción.

- **Acciones y persistencia:** cada revisión es una versión nueva del dato, nunca un `UPDATE` (las tablas son
  de solo alta). `confirmar`, `corregir` y `no_esta` le agregan una versión `revision` que copia la vigente,
  aplica lo corregido (`corregir` pone `metodo_extraccion = humano`) y suma `decision`, `autor` (obligatorio, sin
  espacios laterales), `duracion_seg` y `notas`; las señales que vio la persona son las de esa versión. Cambiar
  de opinión es otra versión. El dato se nombra por su UUID (`dato_id`), en una transacción `BEGIN IMMEDIATE`.
  Desde la ficha se puede revisar de nuevo un dato revisado o descartado, con control de la versión vista.
  La historia de un dato (`revision.historial`, sobre `leer.historia`) muestra cada versión con su etapa,
  autor, decisión, ruteo, valor, evidencia y señales. La ficha permite consultar también métricas y notas
  descartadas, sin incluirlas entre los hechos. Al guardar desde la web se comprueba la versión que se mostró.
  No se contempla que dos
  personas revisen el mismo dato a la vez.
- **Bandeja:** una lista de tareas en dos pestañas, filtrables por emisor o informe con el buscador. «Informes
  por revisar»: los pendientes, de a diez; desplegado, sus señales, CUIT, fecha y emisor con «✓ Está bien» y
  «Corregir», y al lado su PDF página por página desde la portada (`revision.pagina_pdf`). «Datos por revisar»: `v_bandeja` (lo que el router mandó a revisión sin decisión de
  una persona, de menor a mayor `puntaje` con lo que no tiene puntaje primero), de a 25 filas (las lecturas de
  una cifra son una fila y van en la misma página, `revision.contar_filas`), con cuántos datos
  esperan por motivo (cada motivo del router; los de `duda_router`, por señal, `revision.por_motivo`) como
  barras proporcionales, las seis mayores a la vista y el resto en «N motivos más»; tocar una filtra la lista
  (y otra vez, la suelta). Cada dato es una fila plegada: emisor · dato · valor ·
  período · motivo en un badge de color («Valor ilegible» si el literal de un monto o ratio no se lee como
  número, «Falta el cierre», «Falta la escala», «Leída dos veces», «Revisiones distintas» (`conflicto_humano`),
  «Pasó por la IA» (`llm`, sin otra etiqueta de la IA), «La IA no lo verificó» (`llm_agotado`),
  «Encontrado con IA» (las reglas no lo leyeron y el LLM sí, con cita verificada), «Validado con IA» (el LLM
  coincidió con las reglas), «Corregido con IA» (coincidió y completó campos que faltaban, como la escala), «La
  IA leyó otro valor», «No encontrado» (la IA lo buscó y tampoco estaba), «Espera al informe»…). Un dato vacío sin cita dice que no hay
  recorte porque no se encontró, no que falta el PDF, y en su lugar muestra el PDF entero página por página,
  con su `doc_id` y para bajar. Desplegada (solo se dibuja la fila abierta, y escribir en ella
  no vuelve a dibujar la página): a la izquierda, los campos editables de su tipo, las señales de confianza que
  juegan en contra («A revisar: margen inconsistente…», sin el `puntaje`) y dos botones; a la derecha, el
  recorte del PDF con su página y su cita, y el PDF entero para bajar. **✓** dice «Confirmar» y guarda
  `confirmar`; al cambiar un campo pasa a «Guardar corrección» y guarda `corregir` solo con lo cambiado (en una
  fila `null` o con «Valor ilegible», sin cambios, o con un campo que no se puede leer, no se habilita). **✗ No
  está** guarda `no_esta`. Al guardar, un aviso y el dato sale de la lista; con la base bloqueada por una
  escritura, lo avisa y el dato sigue. La pestaña abierta sigue abierta aunque cambie su total. Un duplicado (la misma cifra del informe leída más de una vez, con la misma
  clave natural) es una sola fila con los valores de cada lectura; desplegada, las lecturas son opciones («38,5%
  · pág. 3») más «Otro valor…», que abre los campos, y el recorte de cada lectura va en su pestaña. «✓ Guardar» confirma la
  elegida (o corrige con el otro valor) y marca las demás `no_esta`; «✗ Ninguna está», todas. Las revisiones de
  las lecturas van en una transacción (todas o ninguna) y el tiempo de la revisión, solo en la primera; una
  lectura ilegible no se puede elegir como correcta.
- **Alertas:** pastillas con cuántas alertas lanzó el monitoreo y cuántas subas, bajas y retiros hay; las
  alertas del monitoreo como avisos rojos con sus causas y citas, y los últimos cambios de nota de los informes
  vigentes (emisor, nota y flecha), filtrables por tipo (`revision.listar_alertas`).
- **Recorte del PDF (`revision.recorte`):** PNG del bloque de la cita en su página, con PyMuPDF: la tabla entera
  (su caja sale del documento de Docling que dejó la ingesta: la unión de sus fragmentos en esa página, y siempre
  incluye el renglón de la evidencia) con una franja resaltada a la altura de la celda de
  la evidencia y un borde en la celda, o el párrafo, resaltado entero. Sin caja (un dato del LLM), la página
  entera reducida. Sin el PDF en `OVERSAIGHT_DATA_DIR` (o `data/corpus/pdf/`), lo avisa. No lee un informe del
  holdout fuera de producción.
- **Emisores:** los totales del corpus como pastillas, el buscador (escribir otra búsqueda suelta la elegida) y,
  sin emisor elegido, los últimos informes procesados como una lista: las iniciales del emisor en el color de la
  calificadora, cuándo se publicó y hace cuánto se procesó, y «›» para su ficha (`revision.ultimos_informes`).
  La ficha del emisor elegido: un encabezado
  azul noche con el nombre, el CUIT, las calificadoras y la nota vigente con su perspectiva; debajo, tarjetas con
  un ratio por ejercicio en barras (el de la publicación más reciente de cada cierre anual), notas por informe,
  montos de a un informe (los pesos no se comparan entre informes); la historia de un
  dato como fila de pasos; sus alertas del monitoreo (la misma tarjeta roja de «Alertas», que abre el informe
  del monitoreo) y cambios de nota, y la búsqueda FTS5 en el texto de sus informes.
- **Trazabilidad técnica del monitoreo:** en el informe del monitoreo («Alertas») y al terminar «En vivo», un
  desplegable cerrado con lo que la ejecución registró: modelo, tokens, costo (USD con 4 decimales, redondeado hacia
  arriba), duración (y la del LLM), rondas de control, extracción y hora (la local de la máquina; en el servidor,
  la `TZ` de `compose.yaml`), y las causas que el control de citas descartó, con su página y su motivo
  (`revision.ultimo_monitoreo`, que da `causas` y `descartadas`). Lo que falta no se muestra.
- **Re-auditoría a ciegas:** desactivada para el MVP (sin pestaña, sin segunda ronda ni acuerdo entre
  revisores). La etapa `reauditoria` queda en la base, sin uso; nunca es la vigente.
- **Filas `null`:** un `null` de un dato entero (métrica, notas o factores) que dejó el LLM es una fila con
  `ruta` `null:<campo>` en la bandeja (`llm` o `llm_agotado`). Admite `corregir`, con el valor (nota o enunciado),
  página y cita obligatorios, y `no_esta`; `confirmar` falla.
- **Derivados al revisar un operando:** corregir o descartar una métrica recalcula, en la misma transacción,
  los derivados del informe que salen de ella (misma tabla y columna; `ratios.recalcular`, en `Decimal`) con
  los operandos como quedan vigentes, sin los descartados, salvo los derivados que una persona descartó o
  revisó (manda su revisión). Restaurar un operando descartado también recalcula. Cuando los períodos difieren, la ficha y los operandos
  en la bandeja indican la fórmula y los períodos vigentes. Un derivado automático previo recibe valor `NULL`.
  Si una corrección iguala por primera vez los períodos y los operandos son inequívocos, se crea el derivado
  con evidencia y ruteo, siempre que el informe no publique ese ratio. Si dos tablas compartían una
  lectura unificada, se usa el operando canónico cuando se puede identificar por sus datos y evidencia originales.
  Ante una asociación ambigua el resultado queda sin valor. A cada derivado cuyo valor, metadatos o evidencia
  cambian le agrega una versión `calculo` con autor
  `calculadora` y sin decisión: no es una revisión humana, y nadie más puede firmar como `calculadora`. El
  derivado conserva su ruteo: uno aprobado queda vigente con el valor nuevo; uno en la bandeja muestra el
  recalculado. Si no se puede calcular (un operando descartado o sin valor), queda sin valor. `completar` no
  toca un dato cuya versión vigente es una revisión de una persona o un recálculo de la `calculadora`, aunque
  el LLM traiga otra cosa. Corregir la página o la cita actualiza también la evidencia.
- **Campos corregibles y validaciones:** un campo opcional borrado expresamente queda en `NULL`. Un campo
  editado se guarda con «Guardar corrección». «Confirmar» requiere que los campos del dato conserven los
  valores mostrados al abrirlo. El formulario envía la acción junto con los campos y las notas. Tras el
  guardado muestra informe, UUID, versión y valor de la decisión hasta que se elige revisar otro dato. Un campo
  omitido conserva lo que tenía. Se comprueba la combinación final, incluida la página de una cita narrativa
  aunque solo haya cambiado la página.
  - **Informe:** `cuit` (módulo 11) y `fecha_publicacion` (`YYYY-MM-DD`) van al catálogo; `nombre_impreso`, a
    `emisor`. Confirmarlo exige un CUIT y una fecha válidos en el catálogo.
  - **Métricas:** `valor_literal` interpretado con convención argentina, conservando los dígitos del literal
    también al aplicar el signo negativo, sin dejar un cero negativo (`numbers.parse_value`:
    `1.234` → `1234`, `1.234,5` → `1234.5`; sin literal, el valor), `escala` (solo `currency`), `moneda`,
    `fecha_cierre`, `meses`, `tipo_periodo`, `base_monetaria`, `periodo_original` y `pagina`/`cita` opcionales.
  - **Calificaciones:** `nota`, `instrumento`, `tipo_instrumento`, `alcance_moneda`, `perspectiva`,
    `rating_watch`, `accion` y `pagina`/`cita` opcionales.
  - **Factores:** `tipo`, `categoria`, `polaridad`, `enunciado` y `pagina`/`cita` opcionales. Un factor sin
    categoría o polaridad (empate entre lecturas del LLM) no se confirma ni se corrige sin completarlas.
  - La cita nueva se valida literal contra `fragmento` cuando el dato es texto narrativo (`factor` y notas de
    texto); la de un dato de tabla, o de un informe sin fragmentos, se guarda sin validar.
- **Informe pendiente resuelto:** sus datos esperan con `informe_pendiente`. Al escribirlo, `escribir.guardar`
  guarda en `confianza.ruteo_sin_informe` lo que el router decide con el informe bien. Corregir el catálogo o
  confirmarlo (los informes pendientes de la bandeja) le agrega a cada uno de esos datos una versión `ruteo` con esa
  decisión y el autor de la resolución: los limpios se aprueban y `base.leer` (y con él `monitorear`) los ve;
  los dudosos quedan en la bandeja con su motivo real. Antes de resolver la cabecera, la bandeja muestra los datos
  y exige revisar el informe primero. En un informe aprobado solo se corrige la razón social: el CUIT y la fecha
  se corrigen mientras está pendiente, porque después ningún dato se volvería a rutear con la cabecera nueva.
  Una extracción sin datos figura pendiente en la ficha y en el resumen, pero no en «Informes por revisar» de
  la bandeja: no tiene datos que esperen, así que no hay qué resolver.
  Un `completar` posterior conserva la razón social y la resolución. Si el catálogo o la extracción cambian
  entre preparar y escribir el completado, se rechaza esa escritura. Reextraer
  es otra extracción: lo corregido en el catálogo queda, pero una fecha impresa que sigue sin coincidir vuelve a
  dejar el informe pendiente.
- **Visibilidad del holdout:** producción (`OVERSAIGHT_ENTORNO=produccion`) usa el catálogo entero en revisión,
  monitoreo y router. Fuera de producción, `base.catalogo` entrega los 39 `doc_id` con `split = holdout`
  para excluirlos de esas lecturas y de las decisiones humanas; `monitorear` rechaza además los `test` (del
  benchmark se mira solo el número) y, como antecedentes, excluye `test` y holdout. `ingestar --all` y `extraer --all` procesan
  las cuatro particiones en ambos entornos. Las lecturas requieren una base migrada con catálogo cargado.
- **Estado, despliegue y descarga de la base:** la página Estado es una lista de ajustes: la base (ruta, versión
  del esquema, que lee de la base misma, y sus totales), el último deploy del servidor (rama, commit corto, título, «desplegado
  hace X»). Las novedades de la barra lateral son las últimas cinco corridas de `runs/`: comando, inicio, informes procesados sobre el total y cómo
  terminaron. `completa` (con los errores, si hubo), `cortada` con el motivo (Ctrl+C u otra excepción, del evento
  `cierre` que `registro.Corrida` escribe al salir) o `sin cerrar`: en curso o detenida a la fuerza (OOM,
  `docker stop`), con la hora de su último evento. Una corrida anterior al evento de cierre que dejó su resumen
  al salir dice «terminada, sin registro de cierre».
  La barra lateral explica las migraciones abortadas, los bloqueos SQLite y un registro de despliegue inválido.
  Sin registro dice «Local, sin despliegue». Con `OVERSAIGHT_BASE_PRUEBAS`, las pestañas superiores permiten
  elegir Producción o Testing. La cabecera indica el entorno por nombre, color e icono y muestra la ruta
  de la base. En la VM muestra también la ruta del volumen de artefactos en el host. Testing oculta el
  holdout. Producción muestra todo solo en el servidor (`OVERSAIGHT_ENTORNO=produccion`) y no menciona el
  holdout. En la PC, esa pestaña abre la base local y lo oculta. Cambiar de base descarta el formulario
  anterior y conserva el revisor. Sin `OVERSAIGHT_ENTORNO` también se puede abrir una ruta local con
  visibilidad de desarrollo. «Descargar base» arma al hacer clic una copia SQLite entera de la elegida,
  incluido su holdout, y la nombra con el commit del código que corre. En Testing, «Regenerar Testing»
  (con confirmación) la reemplaza por una copia de Producción, aunque Testing falte o esté rota: mientras
  copia, una espera; al terminar, un aviso de que se regeneró o el error que lo impidió.
- **Deploy sin reextracción (`deploy/desplegar.sh`):** actualiza el código, no los datos. Antes de arrancar la
  interfaz, Compose carga el catálogo si está vacío y migra la base; el registro queda en `runs/despliegue.json`.
  El fallo queda visible con SHA, hora y paso (`imagen`, `migracion` o `web`; en `web` la base ya quedó
  migrada y sirve la web anterior). Ese commit espera un reintento: `--reintentar` o el botón «Reintentar
  despliegue» de la web, que deja `runs/despliegue.reintentar` para la próxima pasada del timer. Deploy, tareas
  y respaldo se ejecutan bajo el mismo bloqueo. Reextraer o ingestar es manual (`deploy/README.md`).
- **Respaldo completo.** `oversaight respaldar` copia producción sin bloquearla, completa en la copia los
  fines de corrida pendientes y guarda las últimas siete copias en `OVERSAIGHT_RESPALDOS`. El timer lo ejecuta
  a las 02:30 de la VM. `--inicial` conserva la primera copia permanentemente y `--pruebas` regenera Testing
  desde el respaldo nuevo.
- **Copia antes de migrar:** si hay migraciones pendientes y la base no está vacía, `base.migrar` la copia a
  `<base>.antes-v<N>` con la versión anterior a la primera migración del lote. Un error de respaldo limpia
  el temporal y detiene la migración.

## Fuera de este programa

No hay API HTTP ni servidor de backend separado (la interfaz HITL corre en local con Streamlit sobre SQLite). El historial es SQLite, no PostgreSQL. Los PDF no se versionan.
