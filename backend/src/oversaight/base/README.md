# Base SQLite del sistema

La base principal es `OVERSAIGHT_BASE` o, por defecto, `artifacts/base/oversaight.sqlite` (fuera de git: trae
texto de los informes). `oversaight extraer` escribe un informe por vez, `oversaight completar` le agrega lo del
LLM y `oversaight cargar --run <run_id>` permite importar la primera extracción de un informe desde
`predictions/` y la ingesta. La base del servidor contiene el catálogo de origen, junto con las presentaciones
salteadas, las extracciones y las revisiones humanas. Las copias locales son independientes. `monitoreo` y
`monitoreo_causa` las escribe `oversaight monitorear`, y `oversaight cargar --run <run_id>` las rearma desde
`runs/<run_id>/alertas/`, sin volver a llamar al LLM.

El esquema está en `migraciones/NNNN_nombre.sql` y esta página lo resume; si se contradicen, manda el SQL. Cada
migración termina con `PRAGMA user_version = N` y `migrar` aplica las que falten (hoy, la versión 18). Si hay
alguna pendiente y la base no está vacía, antes la copia a `<base>.antes-v<N>` (`N`, la versión previa) y borra la
copia anterior: queda la de antes de la primera migración del lote. El bloqueo cubre el respaldo y las migraciones
hasta confirmar la transacción. Si falla la copia o el reemplazo, se limpia el temporal; si una migración
pendiente va a abortar (sin catálogo, o con decisiones o propuestas antes de la 17), aborta antes de copiar. Hay una
conexión de escritura (WAL, claves foráneas activas) y otra de solo lectura (`mode=ro` y `query_only`), que es la
que usa `base.leer`. Todas las tablas son `STRICT`.

`oversaight respaldar` copia producción sin migrarla ni bloquearla: la API de backup lee desde la conexión
de lectura una vista consistente, y mientras tanto las revisiones se siguen guardando. Antes de publicar,
completa en la copia los fines de corrida que no alcanzó a ver: primero las marcas pendientes de
producción y después las filas cerradas en el medio. Publica cada copia completa con fecha UTC y
microsegundos. La rotación conserva siete ejecuciones y excluye `oversaight-inicial.sqlite`, creada una sola
vez con `--inicial`. `OVERSAIGHT_BASE_PRUEBAS` se valida solo con `--pruebas`: un error ahí no frena el
respaldo diario.

`base.regenerar_pruebas` reemplaza Testing por una copia de producción tal como está en ese momento. La
llaman el botón «Regenerar Testing» de la web y `respaldar --pruebas`, que usa el respaldo recién publicado.
Aparta las marcas de cierre de la Testing anterior y las borra al terminar. Sobre una Testing sana restaura
con la API de backup, que respeta a sus lectores. Una transacción de lectura en WAL termina con su vista
previa y ve la copia en la transacción siguiente. Si Testing falta o no se puede leer, borra el archivo con
sus `-wal`, `-shm` y `-journal`, porque SQLite aplicaría un WAL viejo sobre la copia nueva, y publica la
copia. Cada conexión de la web lleva la visibilidad de la base elegida.

En extracción y recarga de predicciones, los procesos de trabajo abren una conexión de lectura por informe
y devuelven filas serializables. Solo el principal abre `base.escritura()`. Con WAL y `synchronous=FULL`,
toma el bloqueo con `BEGIN IMMEDIATE`, compara el informe con lo guardado, le agrega las versiones nuevas y
confirma. La espera por el bloqueo es de 5 s. Otra conexión puede guardar una revisión
entre transacciones. Al terminar una extracción o una carga que escribió, el principal ejecuta
`PRAGMA optimize` y `wal_checkpoint(TRUNCATE)`.
Un lector con una transacción activa puede impedir el truncado. [SQLite WAL](https://sqlite.org/wal.html).

La migración 15 crea `catalogo` (`doc_id`, `archivo`, `sha256`, `razon_social`, `cuit`, `calificadora`,
`fecha`, `split`, `fuentes` como JSON) y `cnv_salteada` (`url`, `motivo`, `fecha`). `archivo` y `sha256` son
únicos. `split` admite `dev`, `test`, `holdout` y `produccion`. El índice `catalogo_emisor_fecha` agrupa las
fechas por CUIT. Con el catálogo vacío, `oversaight cargar --catalogo` restaura los CSV `data/corpus/manifest.csv`
y `data/corpus/cnv_salteadas.csv`. La 16 exige el catálogo cargado. `oversaight exportar --catalogo` regenera
ambos CSV desde la base. Las lecturas del catálogo (la fila de un `doc_id`, el PDF de cada uno, las URL vistas y
los `doc_id` ocultos según el entorno) están en `base/catalogo.py`, aparte de `base/leer.py`: deciden qué se
extrae.

La migración 17 (métricas versionadas) borra el registro final, el staging y los fragmentos del esquema anterior
(`informe`, `hecho`, `nota`, `factor`, `pendiente`, `decision`, `fragmento` y sus vistas) sin convertirlos: todo
se regenera con `extraer`. Se niega a correr si `decision` o `propuesta_llm` tienen filas (`MigracionError`), y
suma a `catalogo` las columnas `fecha_impresa` y `extraccion_id`.

La migración 18 copia todas las versiones de las tres tablas con sus UUID y reconstruye sus índices, vistas y
triggers de solo alta. Conserva los nombres de emisor. Desde esta versión, corregir un nombre lo protege para
todos los informes del CUIT. Para restaurar una base que se migró desde v17 se usa `<base>.antes-v17`
según [la guía de restauración](../../../../deploy/README.md#8-reextraer-y-restaurar-a-mano).

## Grupos de tablas

| Grupo | Tablas | Qué guarda |
|---|---|---|
| Catálogo | `catalogo`, `cnv_salteada`, `emisor` | Los informes descargados (emisor, calificadora y fecha mandan desde acá), sus particiones y fuentes, la extracción vigente, las URL salteadas y el nombre de cada emisor |
| Datos versionados | `ejecucion`, `metrica`, `calificacion`, `factor` | Cada dato con su UUID y una fila por etapa (reglas, LLM, router, revisión, re-auditoría, cálculo), y las ejecuciones que las escribieron |
| Texto | `fragmento`, `fragmento_fts` | El texto narrativo por sección de la última extracción, con búsqueda FTS5 |
| Monitoreo | `monitoreo`, `monitoreo_causa` | Cada ejecución de `oversaight monitorear`, con o sin alerta, y sus causas |
| Completado | `propuesta_llm` | Cada propuesta de `oversaight completar`, de solo alta, que sobrevive a la reextracción |
| Autonomía | `autonomia_baja` | Bajadas automáticas de autonomía; sin uso mientras la autonomía está desactivada |

```mermaid
erDiagram
    catalogo ||--o{ metrica : "doc_id"
    catalogo ||--o{ calificacion : "doc_id"
    catalogo ||--o{ factor : "doc_id"
    catalogo ||--o{ fragmento : "doc_id"
    catalogo }o--o| ejecucion : "extraccion_id (la vigente)"
    ejecucion ||--o{ metrica : "extraccion_id, ejecucion_id"
    ejecucion ||--o{ calificacion : "extraccion_id, ejecucion_id"
    ejecucion ||--o{ factor : "extraccion_id, ejecucion_id"
    propuesta_llm |o--o{ metrica : "propuesta_id"
    propuesta_llm |o--o{ calificacion : "propuesta_id"
    propuesta_llm |o--o{ factor : "propuesta_id"
    fragmento ||..|| fragmento_fts : "rowid = id"
    catalogo |o..o{ monitoreo : "doc_id"
    monitoreo ||--o{ monitoreo_causa : "monitoreo_id (cascada)"

    catalogo {
        TEXT doc_id PK
        TEXT cuit
        TEXT calificadora
        TEXT fecha
        TEXT fecha_impresa
        TEXT extraccion_id FK
    }
    ejecucion {
        TEXT ejecucion_id PK
        TEXT comando "descargar | extraer | completar | monitorear"
        TEXT commit_git
        TEXT inicio
    }
    metrica {
        TEXT metrica_id PK "UUID"
        INTEGER version PK
        TEXT etapa "reglas | llm | ruteo | revision | reauditoria | calculo"
        TEXT ruta
        TEXT ruteo "aprobar | revisar | bloquear | retirar"
        TEXT decision "confirmar | corregir | no_esta"
    }
    calificacion {
        TEXT calificacion_id PK "UUID"
        INTEGER version PK
        TEXT etapa
    }
    factor {
        TEXT factor_id PK "UUID"
        INTEGER version PK
        TEXT etapa
    }
    fragmento {
        INTEGER id PK
        TEXT doc_id FK
        INTEGER orden "UNIQUE con doc_id"
        TEXT categoria
    }
    propuesta_llm {
        INTEGER id PK
        TEXT doc_id "sin FK"
        TEXT clave
        TEXT marca
    }
    monitoreo {
        INTEGER id PK
        TEXT run_id "UNIQUE con doc_id"
        TEXT doc_id "sin FK"
    }
    monitoreo_causa {
        INTEGER id PK
        INTEGER monitoreo_id FK
    }
```

- **Línea continua:** clave foránea. **Línea punteada:** sin clave foránea (`monitoreo` y `propuesta_llm`
  nombran el informe por `doc_id` y sobreviven a la reextracción; `fragmento_fts` es una tabla virtual FTS5 cuyo
  `rowid` es `fragmento.id`).
- El diagrama muestra solo las claves y algunas columnas de referencia; el detalle está en [Tablas](#tablas).

## Cómo se escribe un informe

`base.escribir.preparar` (con un `Paquete`: extracción, documento, confianza, contexto del LLM y `comando`) arma el
informe sin tocar la base (en `extraer` y `cargar --run` en paralelo, en un proceso hijo), y `guardar_filas`
escribe sus versiones nuevas en una transacción, en el proceso principal; `guardar` hace las dos. Si algo falla, `ROLLBACK`: no quedan filas
a medias. Ninguna fila se modifica ni se borra (triggers de solo alta).

- **`extraer`** registra su ejecución en `ejecucion`, reemplaza los fragmentos y deja `catalogo.extraccion_id`
  (la extracción vigente) y `catalogo.fecha_impresa` en esa ejecución. Cada dato recibe un UUID nuevo, una
  versión de datos (`reglas` o `calculo` para un derivado) y otra del router (`ruteo`).
- **`completar`** escribe sobre la extracción vigente. Antes de armar los pedidos y otra vez al guardar, compara
  las lecturas deduplicadas de las reglas con los datos y la evidencia originales que guardó `extraer`.
  Si difieren, pide reextraer y revierte la escritura de las versiones del informe.
  Los derivados automáticos usan los operandos vigentes de igual cierre, meses y tipo de período. Si los períodos
  difieren, un derivado automático anterior recibe un `calculo` sin valor. Una revisión humana prevalece.
  Cuando los períodos coinciden por primera vez tras corregir un operando, se crea el derivado con evidencia y ruteo.
  Si el LLM le completó el período o la escala a un dato, le agrega una versión `llm` y un `ruteo` con el
  mismo UUID. Un derivado recalculado
  recibe `calculo` y `ruteo`; un dato que agregó el LLM recibe un UUID con `llm` y `ruteo`; un `null` de un dato
  entero (`null_confirmado` o `llm_agotado`) deja una fila con sus columnas de datos vacías. A un dato igual le
  agrega solo un `ruteo`, si el router decide otra cosa y ninguna persona lo revisó. Completar dos veces sin
  cambios no escribe nada.
- **`cargar --run`** importa las predicciones de `extraer` solo cuando el informe carece de extracción.
  Si la corrida histórica mezclaba períodos, omite el ratio incompatible y conserva los operandos. La huella
  sigue correspondiendo a la predicción original completa.
  Si su `run_id` ya es el vigente, una predicción idéntica se saltea bajo el bloqueo de escritura.
  Un contenido distinto o cualquier otro `run_id` vigente da error. Para cambiar de extracción se usa
  `extraer --force`. Para llevar a otra base el completado y las revisiones se copia el archivo SQLite.
  Desde v18, `catalogo.huella_prediccion` guarda el SHA-256 del JSON canónico de la extracción validada,
  con sus derivados. En extracciones heredadas de v17 se cotejan los datos y la evidencia de las primeras
  versiones escritas por la extracción, la fecha impresa y el `config_hash` cuando consta. Así, una
  corrección humana posterior del nombre o de la cabecera se conserva.

Cada versión copia la anterior y le agrega lo suyo. Lo que se lee hoy se compara con la última versión que
escribió el programa solo (sin autor: ni una `revision` de una persona ni un `calculo` de la `calculadora`): lo
que corrigió una persona o recalculó la calculadora manda: un dato cuya vigente es una `revision` o un
`calculo` de la calculadora no se toca, aunque el LLM traiga otra cosa. Si leen otra cosa, la versión de datos nueva no hereda el ruteo, la confianza ni la revisión de
la anterior: se rutea y se revisa de nuevo. Las señales van con la versión `ruteo`. El estado del informe sale
de lo que leyeron las reglas: lo que el LLM completó del informe (la fecha impresa) no lo aprueba.

1. **Identidad (`ruta`).** Un dato que leyeron las reglas se reconoce por su posición en la lista de las reglas
   (`metrics[3]`, `ratings[0]`, `factors[1]`), que no cambia aunque el LLM le complete el período; un derivado,
   por su clave (`derivado|<clave>`); uno que agregó el LLM, por su lista, su clave y el orden entre los de igual
   clave (`metrics+<clave>#1`). Un `null` del LLM muestra su campo (`null:metrics.ventas`). La clave del pedido
   en `propuesta_llm` distingue los UUID cuando dos tablas generan el mismo campo o la misma clave natural.
   Invertir el orden de esos pedidos conserva las rutas y los UUID de las lecturas anteriores.
2. **Estado del informe.** Queda pendiente si tiene alguna de estas señales; entonces todos sus datos van a
   revisión con motivo `informe_pendiente` y las señales del informe en `senales`:

   | Señal | Cuándo |
   |---|---|
   | `sin_extraccion` | No hay extracción para el informe |
   | `sin_cuit` | La fila de `catalogo` no trae el CUIT |
   | `cuit_invalido` | El CUIT no tiene 11 dígitos o falla el dígito verificador |
   | `sin_fecha` | El catálogo no trae una fecha válida |
   | `fecha_invalida` | La fecha impresa no existe en el calendario |
   | `fecha_no_coincide` | La fecha impresa no es la del catálogo |
   | las de `report.revision.senales` | Las que dejó la extracción en el informe, salvo `informe_sin_emisor` (el emisor sale del catálogo) |

   Emisor, calificadora y fecha de las lecturas salen siempre del catálogo; la razón social impresa va a
   `emisor.nombre`. Con el informe pendiente, `confianza.ruteo_sin_informe` guarda lo que el router decide
   con el informe bien (ruteo, motivo y señales sin las del informe). Resolverlo (`revision`: corregir el
   catálogo o confirmarlo) le agrega a cada uno de esos datos una versión `ruteo` con esa decisión y el autor
   de la resolución. La operación valida el CUIT y la fecha final del catálogo y requiere el ruteo alternativo
   de todos los datos que esperan. Hasta resolver la cabecera, los datos se pueden consultar. La escritura de
   una revisión individual exige que el informe esté resuelto. Una extracción sin datos sigue pendiente.
   Al completar se respeta la razón social guardada y se comprueba que la extracción, la fecha, el CUIT y la
   resolución sigan siendo los mismos que al preparar las filas. Cada ruteo automático se guarda sin autor humano.
3. **Router.** `router.decidir` da `ruteo` y `motivo` (ver `SPECS.md`, «Router»): aprueba solo la lectura limpia
   de las reglas; todo lo que tocó el LLM va a revisión (`llm` o `llm_agotado`).
4. **Duplicados por columnas.** Dos métricas consistentes en distintas tablas
   (`ratios.derivados.claves_resueltas`) se guardan una vez, la de mayor precisión (la extracción cruda en
   `predictions/` queda intacta). Dos datos de la misma ejecución con la misma clave (`base/claves.py`) que dicen
   lo mismo se guardan una vez; si dicen otra cosa, los dos van a revisión con motivo `duplicado` y la señal
   `clave_repetida`.
5. **Fragmentos.** Se arman al extraer, también para un informe pendiente (`base.fragmentos`).

## Clave natural (`base/claves.py`)

Al completar o revisar, dos UUID con igual clave y contenido cuentan una vez. Se conserva la revisión humana,
después la regla limpia y luego la primera posición. Entre dos revisiones iguales gana la primera posición.
La copia conserva su historia y recibe un ruteo `retirar`, motivo `repetido`, con `confianza.igual_a`.

Una revisión humana alcanza. Si las revisiones humanas discrepan para la misma clave, queda la más reciente (la
de mayor `rowid`) y las otras reciben un ruteo `retirar`, motivo `conflicto_resuelto`, con
`confianza.reemplazado_por`: la copia que queda del contenido de la más reciente, nunca una que se retira como
`repetido`. Una base anterior puede tener filas `conflicto_humano` (v18 y v19 suspendían ambas y pedían una
tercera persona): se resuelven igual la próxima vez que se concilia el informe. Revisar una de ellas le devuelve
el `ruteo`, el `motivo` y la `confianza` de su última revisión, y recalcula los derivados que salen de ella.

Si una respuesta vigente para la huella actual deja de proponer un dato que nació del LLM, se retira con
`sin_propuesta` salvo que tenga una decisión humana. Un `null` retirado señala `confianza.reemplazado_por`
cuando hay un único reemplazo. El valor del LLM pasa a hechos al confirmarlo. Los pedidos sin respuesta por
tope o falla conservan lo anterior. La ficha muestra motivos y UUID relacionados en la historia.

Reconoce dos lecturas de la misma cifra dentro de una ejecución (duplicados) y arma la `ruta` de un dato que
agregó el LLM. No es la identidad del dato (esa es el UUID). Es texto con partes separadas por `|` (una parte
`NULL` queda vacía):

| Dato | Formato | Ejemplo |
|---|---|---|
| Métrica | `metrica\|indicador\|cierre o encabezado\|meses\|tipo\|moneda\|base` | `metrica\|ebitda\|2023-12\|12\|fiscal_year\|ARS\|` |
| Nota | `nota\|instrumento\|tipo de instrumento\|alcance de moneda` | `nota\|Emisor de largo plazo\|issuer_long_term\|local` |
| Factor | `factor\|tipo\|categoría\|12 primeros caracteres del sha256 del enunciado` | `factor\|rating_driver\|rentabilidad_flujos\|3f9a…` |

El período de la métrica es `period_end` y, si no hay, el encabezado tal como figura (`period_raw`).

## Tablas

Convenciones: los decimales van en `TEXT` (el `Decimal` canónico, nunca `REAL`) y se leen como `Decimal`; las
fechas, en ISO; `NULL` es «el informe no lo dice», nunca cero. Los JSON van en `TEXT`. Los valores con lista
cerrada tienen su `CHECK`, con el vocabulario del contrato del sistema (`backend/src/oversaight/schema.py`).

Desde v19, `catalogo.completado_id` identifica la extracción cuyos pedidos terminaron. Se escribe junto con
las versiones de completado. Un informe nuevo o con pedidos pendientes vuelve a entrar en la tarea diaria.
Al cambiar la extracción, el identificador anterior deja de coincidir. Con `monitoreo.extraccion_id`, el lote
vuelve a detectar lo ya monitoreado (`ejecuciones.monitoreadas`) y monitorea solo si una revisión cambió el
resultado.

### `emisor`

| Columna | Tipo | Qué guarda |
|---|---|---|
| `cuit` | TEXT PK | CUIT del catálogo, 11 dígitos |
| `nombre` | TEXT | Razón social corregida por una persona o leída en el informe |
| `nombre_corregido` | INTEGER | Vale 1 desde una corrección humana del nombre en v18. Los nombres heredados de v17 conservan su texto con marca 0 |

### `ejecucion`

Una fila por corrida de `descargar`, `extraer`, `completar` o `monitorear` (`ejecucion_id` = el `run_id` de
`runs/<run_id>/`). En monitoreo se registra el inicio antes de la detección. Descarga, extracción, completado
y monitoreo conservan la hora del cierre también al salir por una excepción, y un fallo al registrarla no tapa
el error ni el resultado de la corrida: se avisa en la consola y el comando sale con código 1. Antes de actualizar `fin`, el escritor
guarda esa hora en `<base>.cierres/`, junto al archivo SQLite. Si otro proceso bloquea la base, la marca
queda pendiente. La siguiente apertura de escritura recupera la hora original para esa corrida. Una consulta
de solo lectura puede ver `fin` en `NULL` hasta entonces. Si el monitoreo guardó su JSON y falló la
escritura del resultado, `oversaight cargar --run <run_id>` recupera el resultado y los cierres pendientes.
Si la apertura encuentra la base tomada, deja las marcas para la siguiente y abre igual. La extracción que
importa `cargar --run` toma el inicio, el fin y el commit de `runs/<run_id>/meta.json`, salvo que ya hubiera
cerrado en esta base. Un respaldo de solo lectura contiene lo ya confirmado en SQLite. Para incluir los cierres pendientes,
abrí primero la base original para escritura después de liberar el bloqueo.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `ejecucion_id` | TEXT PK | La corrida |
| `comando` | TEXT NOT NULL | `descargar`, `extraer`, `completar` o `monitorear` |
| `commit_git` | TEXT | `OVERSAIGHT_COMMIT`, el SHA grabado en la imagen al construirla o `git rev-parse HEAD` en el clon local, en ese orden. Si se desconoce, `NULL` |
| `config_hash` | TEXT | Hash de la configuración de la ingesta con que se leyó el PDF |
| `inicio`, `fin` | TEXT | Cuándo empezó y terminó (ISO, segundos). `fin` queda `NULL` hasta que se registra el cierre |

`catalogo` suma `fecha_impresa` (la fecha que leyeron las reglas en el PDF, sin validar) y `extraccion_id`
(→ `ejecucion`: la extracción vigente del informe; `NULL` si nunca se extrajo).

### `metrica`, `calificacion` y `factor` (datos versionados, solo de alta)

Una fila por etapa de cada dato. PK `(<dato>_id, version)`: el UUID (`metrica_id`, `calificacion_id`,
`factor_id`) se asigna al insertar el dato y `version` arranca en 1 y suma uno por etapa. Seis triggers rechazan
`UPDATE` y `DELETE`. Índices `(doc_id, extraccion_id)`. Columnas comunes:

| Columna común | Qué guarda |
|---|---|
| `doc_id` | TEXT NOT NULL → `catalogo` |
| `extraccion_id` | → `ejecucion`: la ejecución de `extraer` a la que pertenece el dato (igual en todas sus versiones) |
| `ejecucion_id` | → `ejecucion`: la que escribió esta versión; `NULL` en las de una persona |
| `etapa` | `reglas`, `llm`, `ruteo`, `revision`, `reauditoria` o `calculo` |
| `ruta` | Identidad del dato dentro de la extracción (ver [Cómo se escribe](#cómo-se-escribe-un-informe)) |
| `metodo_extraccion` | `regla`, `llm` o `humano` |
| `pagina`, `cita`, `bloque_ref` | De la primera evidencia: página (1 = primera), cita literal y `self_ref` de Docling |
| `evidencia` | JSON: la lista completa de evidencias, con tabla, fila, columna y `bbox` |
| `senales` | JSON: las señales de la extracción, más `clave_repetida` y las del informe si quedó pendiente |
| `marca` | `llm_propuesta_verificada`, `null_confirmado` o `llm_agotado` (lo que dejó el LLM) |
| `propuesta_id` | → `propuesta_llm`: la propuesta de la que salió la versión `llm` |
| `confianza` | JSON con `tipo_dato`, `senales`, `faltantes`, `incidencias` y `puntaje` (D02) |
| `cerrado_candidato` | `1` si cumple las condiciones de candidato de D02, `0` si no (o con `clave_repetida`) |
| `puntaje` | 0–1, para ordenar la cola (`config/sistema/confianza.yaml`); nunca se muestra |
| `ruteo`, `motivo` | `aprobar`, `revisar`, `bloquear` o `retirar`. La conciliación agrega los motivos `repetido`, `sin_propuesta`, `conflicto_humano` y `conflicto_resuelto` |
| `decision`, `autor`, `notas`, `duracion_seg` | La revisión de una persona: `confirmar`, `corregir` o `no_esta` (obligatorios en `revision`). `autor` también en un `calculo` de la `calculadora` y en el `ruteo` que resolvió el informe |
| `creado_en` | Cuándo se escribió la versión (ISO) |

En una fila `null` del LLM las columnas de datos van vacías (`valor`, `nota` o `enunciado` `NULL`); una métrica
lleva el `concepto` y el `tipo` del catálogo.

**`metrica`**: una métrica para un período.

| Columna | Qué guarda | Sale de |
|---|---|---|
| `concepto` | Id del catálogo (`ebitda`, `deuda_total`…) | `metric` |
| `etiqueta_original` | Rótulo de fila tal como figura | `label_original` |
| `valor_literal` | Valor tal como figura: «(5.904)», «11,06», «-1,7x» | `value_raw` |
| `valor` | `Decimal` normalizado; `NULL` si es ambiguo o falta | `value` |
| `tipo` | `currency`, `percent` o `times` | `kind` |
| `moneda` | `ARS` o `USD` | `currency` |
| `escala` | `unidades`, `miles`, `millones`, `miles_de_millones`; `NULL` en % y múltiplos | `scale` |
| `base_monetaria` | Base declarada (p. ej. moneda homogénea) | `currency_basis` |
| `periodo_original` | Encabezado del período tal como figura: «2T 2022» | `period_raw` |
| `fecha_cierre` | Mes de cierre, `YYYY-MM` | `period_end` |
| `meses` | Duración, de 1 a 12 | `period_months` |
| `tipo_periodo` | `fiscal_year`, `interim` o `ltm` | `period_type` |
| `anualizado` | `0`, `1` o `NULL` | `anualizado` |
| `origen` | `extracted`, `derived` o `inferred` | `origin` |

**`calificacion`**: una calificación de un instrumento.

| Columna | Qué guarda | Sale de |
|---|---|---|
| `instrumento` | Instrumento tal como figura; `NULL` si no se lee | `instrument` |
| `tipo_instrumento` | `issuer_long_term`, `issuer_short_term`, `debt_instrument`, `equity`, `other` | `instrument_type` |
| `alcance_moneda` | `local`, `foreign` o `unspecified` | `currency_scope` |
| `nota` | Nota tal como figura: «AA-(arg)», «AAA.ar» | `rating` |
| `perspectiva` | `estable`, `positiva`, `negativa`, `en_desarrollo` | `outlook` |
| `rating_watch` | Revisión especial: `positiva`, `negativa`, `en_desarrollo` | `rating_watch` |
| `accion` | `assigned`, `affirmed`, `upgraded`, `downgraded`, `withdrawn`, `not_stated` | `action` |
| `nota_anterior` | Solo si este informe la menciona | `previous_rating` |
| `perspectiva_anterior` | Ídem | `previous_outlook` |

**`factor`**: un factor cualitativo. Puede quedar sin categoría ni polaridad (empate entre lecturas del LLM):
entonces va a revisión con `duda_router`.

| Columna | Qué guarda | Sale de |
|---|---|---|
| `tipo` | `rating_driver`, `upgrade_trigger` o `downgrade_trigger` | `kind` |
| `categoria` | Categoría de `catalog.FACTOR_CATEGORIES` | `category` |
| `polaridad` | `positive`, `negative` o `mixed` | `polarity` |
| `enunciado` | Síntesis del factor | `statement` |
| `origen` | `extracted`, `derived` o `inferred` | `origin` |

### `autonomia_baja` (solo de alta)

Bajadas automáticas de `autonomous` a `calibration` disparadas por vigilancia (`vigilancia.py`, migración
`0012_vigilancia.sql`). Sin uso mientras la autonomía esté desactivada (`autonomia.yaml`, `activa: false`). Dos triggers rechazan `UPDATE` y
`DELETE`. Índice `autonomia_baja_grupo_version (grupo, version, fecha, id)`. Manda sobre `config/sistema/autonomia.yaml`
hasta que el yaml declare una `fecha` estrictamente posterior.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | Orden de registro |
| `grupo` | TEXT NOT NULL | Grupo `calificadora · tipo_dato · origen` |
| `version` | TEXT NOT NULL | Versión compuesta del grupo |
| `alarma` | TEXT NOT NULL | `'B'` (bandas sin etiquetas) o `'C'` (ventana de auditoría) |
| `motivo` | TEXT NOT NULL | Descripción legible del desvío o error que disparó la bajada |
| `fecha` | TEXT NOT NULL | Marca de tiempo ISO de la bajada |
| `run_id` | TEXT NOT NULL | Corrida que registró la bajada |

### `propuesta_llm` (solo de alta)

Una fila por pedido y corrida de `oversaight completar` (migraciones `0008_propuesta_llm.sql` y
`0009_propuesta_factores.sql`). La escribe
`base.propuestas.guardar` en una transacción. Sin clave foránea al catálogo: reextraer un informe no la borra. Dos triggers rechazan `UPDATE` y `DELETE`. Índice `propuesta_llm_pedido (doc_id, clave, huella, id)`.

- `completar` pregunta solo los pedidos sin una fila con la misma `clave`, `huella` y `version`.
- `completar` pone en el informe la última propuesta (la de `id` mayor) de cada pedido cuya `huella` sigue
  siendo la del pedido actual, de cualquier versión: después de reextraer, el dato del LLM vuelve sin llamarlo,
  con su marca y un UUID nuevo (la revisión se hace de nuevo). `extraer` y `cargar` no las aplican.
- `null_confirmado` y `llm_agotado` no dejan dato en la extracción; los de un dato entero dejan en la base una
  fila `null:<campo>` vacía, que va a revisión.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | Orden de las propuestas |
| `doc_id` | TEXT NOT NULL | El informe |
| `clave` | TEXT NOT NULL | Clave del pedido: origen, tipo, campo y período tal como figura o nota (no la clave natural del dato, que el LLM puede completar) |
| `huella` | TEXT NOT NULL | Hash de lo que vio el LLM: tipo, campo, período, descripción y fragmento |
| `version` | TEXT NOT NULL | Modelo, proveedor de destino, esfuerzo, semilla, lecturas y versión del prompt |
| `perfil_hash` | TEXT | Hash del YAML del perfil de la calificadora con que leyeron las reglas |
| `modelo_respondio` | TEXT | Modelo real que respondió en las llamadas del grupo (migración 11) |
| `origen` | TEXT NOT NULL | `null` o `incidencia` |
| `tipo` | TEXT NOT NULL | `metricas`, `notas`, `atributos`, `informe` o `factores` |
| `campo` | TEXT NOT NULL | `metrics.<id>`, `ratings`, `report.issuer_name`, `report.report_date` o `factores` |
| `marca` | TEXT NOT NULL | `llm_propuesta_verificada`, `null_confirmado` o `llm_agotado`; los datos van vacíos salvo en la primera |
| `datos` | TEXT NOT NULL | JSON: los datos propuestos, en el contrato (en `factores`, `[{"factor": …, "lecturas": […]}]`) |
| `lecturas` | TEXT NOT NULL | JSON: cada lectura cruda (respuesta, si verificó, motivo, reintento), para la coincidencia de D02 |
| `motivo` | TEXT | Por qué se agotó |
| `tokens_entrada`, `tokens_salida`, `costo_usd`, `duracion_ms` | | La parte de las llamadas del grupo que le toca al pedido; el costo en `TEXT` |
| `run_id`, `creado_en` | TEXT NOT NULL | La corrida y cuándo |

### `monitoreo` y `monitoreo_causa` (solo de alta)

Una fila por ejecución de `oversaight monitorear`, con o sin alerta (migración `0007_monitoreo.sql`). La escribe
`base.ejecuciones.escribir` desde el contenido del JSON (`runs/<run_id>/alertas/<doc_id>.json`), en una
transacción, después de escribir el JSON; si la base falla no quedan filas a medias, y la ejecución se recupera con
`cargar --run`. El JSON sigue siendo la salida completa: la configuración entera del agente, los tokens de caché,
las notas de cada previo, el resumen descartado y las cifras sin fuente quedan solo ahí. Solo se lee el formato
del JSON posterior a D0i (con `nuevo.notas`). Cuatro triggers rechazan `UPDATE` y `DELETE` en las dos tablas:
repetir el monitoreo agrega una fila. `UNIQUE (run_id, doc_id)`: si la ejecución ya está, se saltea, así que
recargar una corrida no la duplica. Índices `monitoreo_informe (doc_id, ejecutado_en, id)` y
`monitoreo_emisor_fecha (cuit, calificadora, fecha_publicacion)`.

`cuit`, `calificadora` y las fechas repiten datos del catálogo a propósito: son la foto de lo que vio la
detección, porque el informe puede cambiar al reprocesarlo. `alerta` no es columna: la calculan las vistas.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | |
| `run_id` | TEXT NOT NULL | La corrida de `monitorear` |
| `extraccion_id` | TEXT | Extracción que leyó el monitoreo. NULL en resultados históricos sin esa identidad |
| `ejecutado_en` | TEXT | Inicio de la ejecución (ISO, segundos, en UTC con `+00:00`, para que ordenen igual las corridas del servidor y de una notebook); `NULL` en corridas anteriores a D0j |
| `mlflow_run_id` | TEXT | El run de MLflow; ídem |
| `doc_id` | TEXT NOT NULL | El informe monitoreado (sin clave foránea) |
| `cuit` | TEXT | CUIT del informe nuevo; ídem |
| `calificadora`, `fecha_publicacion` | TEXT | Del informe nuevo |
| `doc_id_anterior`, `fecha_anterior` | TEXT | El anterior (`previos[0]`); `NULL` sin previos |
| `motivo` | TEXT NOT NULL | `downgrade`, `upgrade`, `sin_cambio`, `nota_fuera_de_escala`, `sin_fecha`, `sin_cuit`, `sin_calificadora`, `sin_anterior`, `nota_nueva_sin_aprobar`, `sin_nota_de_emisor` o `anterior_sin_nota_aprobada` |
| `comparaciones` | TEXT NOT NULL | JSON, siempre una lista (`[]` sin comparación): las notas que comparó la detección |
| `resumen`, `resumen_origen` | TEXT | El resumen y `llm` o `plantilla`; los dos `NULL` sin alerta |
| `causas_propuestas`, `rondas_de_control` | INTEGER | Del análisis; `NULL` sin alerta |
| `modelo` | TEXT NOT NULL | El modelo configurado |
| `version_prompt`, `versiones_skills` | TEXT | Versión del prompt y JSON con la de cada skill usada; `NULL` sin alerta |
| `llamadas`, `tokens_entrada`, `tokens_salida` | INTEGER | Uso del LLM; `NULL` sin alerta o si el proveedor no lo informó |
| `costo_usd` | TEXT | `Decimal` en texto (puede venir en notación científica); `NULL` si falta |
| `duracion_ms`, `duracion_llm_ms` | INTEGER | La ejecución entera y las llamadas al LLM, en milisegundos (`>= 0`) |

Cada elemento de `comparaciones` es una nota de `nuevo.notas` cuyo tipo y alcance también están en el anterior,
con los nombres de columna de `calificacion` (la nota del informe anterior va en `anterior.nota`, para no
confundirla con `calificacion.nota_anterior`, que es la que menciona el informe). Hoy `tipo` vale solo `nota`; D12 sumará otros tipos
como elementos nuevos:

```json
{"tipo": "nota", "tipo_instrumento": "issuer_long_term", "alcance_moneda": "local", "instrumento": "Emisor",
 "anterior": {"nota": "A-.ar", "perspectiva": "estable"}, "nueva": {"nota": "BB.ar", "perspectiva": null},
 "notches": 5}
```

`notches` positivo es baja; `null`, fuera de escala.

`monitoreo_causa`, una fila por causa aceptada (`aceptada = 1`) o descartada (`0`), con `monitoreo_id` →
`monitoreo` en cascada, `orden` (posición en su lista del JSON: `causas` o `causas_descartadas`), `enunciado`,
`doc_id`, `pagina` y `cita`. Una descartada trae además `error`, `ronda` y `posicion` (de su `id`
«ronda-posición»); en una aceptada son `NULL`, porque el JSON no dice en qué ronda pasó. `UNIQUE (monitoreo_id,
aceptada, orden)`.

Una revisión humana futura nombrará una ejecución por su clave natural `(run_id, doc_id)`, y una causa por
`(run_id, doc_id, aceptada, orden)`: así sobrevive a borrar la base y rearmarla con `cargar`, donde cambian los
`id`. Una migración que rearme `monitoreo` (por un valor nuevo de `motivo`) tiene que tener en cuenta que, con las
claves foráneas activas, `DROP TABLE monitoreo` dispara la cascada sobre `monitoreo_causa`, que es de solo alta.

### `fragmento` y `fragmento_fts` (texto)

El texto de la capa body de Docling por sección, sin tablas, furniture ni descargo legal, de la última
extracción: `extraer` lo reemplaza (no se versiona). Cómo se arman, de
punta a punta (tipografía, secciones, categorías y búsqueda, con ejemplos): `SPECS.md`, «Texto narrativo»; el porqué de cada regla, explicado para una persona:
[`ingesta/README.md`](../ingesta/README.md).

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | Es el `rowid` de `fragmento_fts` |
| `doc_id` | TEXT NOT NULL → `catalogo` | |
| `orden` | INTEGER NOT NULL | Posición en el informe (`UNIQUE (doc_id, orden)`) |
| `seccion` | TEXT | Título original de la sección (un título partido en dos líneas, unido); `NULL` antes del primer título real |
| `seccion_padre` | TEXT | Título de la sección de la que cuelga la subsección `seccion` (tipografía del PDF); `NULL` si `seccion` es una sección o no hay tipografía |
| `rotulo` | TEXT | Rótulo en negrita que abre el fragmento («Sólido perfil operativo:»), que también está en `texto`; `NULL` si no hay |
| `categoria` | TEXT NOT NULL | Categoría de `config/sistema/secciones.yaml` (`otra` si ninguna regla; antes del primer título, la `sin_titulo` de la calificadora); índice propio |
| `pagina_desde`, `pagina_hasta` | INTEGER | Páginas que abarca |
| `texto` | TEXT NOT NULL | El texto de la sección |
| `bloque_refs` | TEXT NOT NULL | JSON: `self_ref` de Docling de cada ítem |

`fragmento_fts` es una tabla virtual FTS5 de contenido externo sobre `seccion` y `texto` (no copia el texto;
tres triggers la mantienen al día). El tokenizador quita acentos: «calificacion» encuentra «calificación».

## Vistas

| Vista | Qué devuelve |
|---|---|
| `v_metrica_vigente`, `v_calificacion_vigente`, `v_factor_vigente` | Última versión de cada UUID de la extracción vigente (excepto `reauditoria`), con CUIT, calificadora, fecha y estado. Se publican `aprobado` y `revisado`. La bandeja muestra `pendiente`. Un descarte humano queda `descartado` y un retiro queda `retirado`. |
| `v_bandeja` | Lo `pendiente` de las tres, con `tipo_dato`, `dato_id`, `ruta`, `ruteo`, `motivo`, señales y confianza |
| `v_ultimo_monitoreo` | La última ejecución del monitoreo de cada `doc_id` (por `ejecutado_en` y después por `id`), con `alerta` (1 si algún elemento de `comparaciones` bajó) y `notches_max` |
| `v_alerta` | Las de `v_ultimo_monitoreo` con `alerta = 1`: una fila por informe |

## Lecturas (`base/leer.py`)

Por la conexión de solo lectura. Las de métricas y notas cuentan solo lo `aprobado` o `revisado` de las vistas
de lo vigente; las de un emisor, solo informes publicados **antes** de la fecha de corte.
- `hechos(conexion, cuit, fecha_corte, calificadora=None)` y `hechos_de(conexion, doc_id)`: métricas con
  `valor` como `Decimal`. `notas(conexion, doc_id)`: calificaciones.
- `informe(conexion, doc_id)`: CUIT, calificadora y fecha del catálogo, `config_hash` de su extracción y
  `estado` (`pendiente` si sus datos esperan con `informe_pendiente`). `informes_previos`: los anteriores del
  emisor y la calificadora.
- `historia(conexion, tipo, dato_id)`: todas las versiones de un dato, de las reglas a la última.
- `escrito(conexion, doc_id)`: si el informe tiene una extracción. `tiene_nota(conexion, doc_id, tipo)`: si trae
  una nota de ese tipo en cualquier estado salvo descartada (una pendiente sin tipo cuenta).
- `buscar(conexion, texto, cuit, fecha_corte, categoria=None)`: hasta 10 fragmentos con todas las palabras
  (cada una como frase FTS5, nunca como sintaxis), ordenados por `bm25` (el título pesa el doble), con un
  `extracto`. Sin categoría saltea el texto fijo (`metodologia_glosario` y `administrativo`, también las
  definiciones de las notas en el anexo del dictamen de FIX).
- `alertas(conexion, cuit=None, calificadora=None)`: las filas de `v_alerta`, con el nombre del emisor y `bajas`,
  las comparaciones que bajaron. `causas(conexion, monitoreo_id)`: las causas aceptadas de una ejecución, en su
  orden. No filtran el holdout: fuera de producción lo hace `revision.listar_alertas`.

## Consultas de ejemplo

```sql
-- Alertas vigentes: cada nota que bajó, con su alcance y sus notches.
SELECT a.doc_id, a.calificadora, c.value ->> '$.alcance_moneda' AS alcance,
       c.value ->> '$.anterior.nota' AS antes, c.value ->> '$.nueva.nota' AS ahora, c.value ->> '$.notches'
FROM v_alerta a, json_each(a.comparaciones) c WHERE c.value ->> '$.notches' > 0;

-- Lo que espera revisión, por motivo.
SELECT tipo_dato, motivo, COUNT(*) FROM v_bandeja GROUP BY 1, 2 ORDER BY 3 DESC;

-- Serie de EBITDA anual de un emisor, aprobada o revisada.
SELECT fecha_publicacion, fecha_cierre, valor, moneda, escala, pagina
FROM v_metrica_vigente
WHERE cuit = ? AND concepto = 'ebitda' AND tipo_periodo = 'fiscal_year' AND estado IN ('aprobado', 'revisado')
ORDER BY fecha_publicacion, fecha_cierre;

-- El recorrido de una métrica, de las reglas a la vigente.
SELECT version, etapa, ejecucion_id, valor, fecha_cierre, ruteo, motivo, decision, autor
FROM metrica WHERE metrica_id = ? ORDER BY version;
```
