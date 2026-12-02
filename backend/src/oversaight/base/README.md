# Base SQLite del sistema

Un solo archivo SQLite: `OVERSAIGHT_BASE` o, por defecto, `artifacts/base/oversaight.sqlite` (fuera de git: trae
texto de los informes). `oversaight extraer` escribe un informe por vez y `oversaight cargar --run <run_id>` puede rearmar su
extracción desde la corrida y la ingesta. La base del servidor contiene el catálogo de origen, junto con las
presentaciones salteadas, las decisiones humanas y las extracciones. Las copias locales son independientes.
`monitoreo` y `monitoreo_causa` tampoco dependen de `informe`: las escribe `oversaight monitorear`, y
`oversaight cargar --run <run_id>` las rearma desde `runs/<run_id>/alertas/`, sin volver a llamar al LLM.

El esquema está en `migraciones/NNNN_nombre.sql` y esta página lo resume; si se contradicen, manda el SQL. Cada
migración termina con `PRAGMA user_version = N` y `migrar` aplica las que falten (hoy, la versión 16). Hay una
conexión de escritura (WAL, claves foráneas activas) y otra de solo lectura (`mode=ro` y `query_only`), que es la
que usa `base.leer`. Todas las tablas son `STRICT`.

En extracción y recarga de predicciones, los procesos de trabajo abren una conexión de lectura por informe
y devuelven filas serializables. Solo el principal abre `base.escritura()`. Con WAL y `synchronous=FULL`,
toma el bloqueo con `BEGIN IMMEDIATE`, recupera las correcciones humanas más recientes a datos `null`,
reemplaza un informe y confirma. La espera por el bloqueo es de 5 s. Otra conexión puede guardar una revisión
entre transacciones. Al terminar, el principal ejecuta `PRAGMA optimize` y `wal_checkpoint(TRUNCATE)`.
Un lector con una transacción activa puede impedir el truncado. [SQLite WAL](https://sqlite.org/wal.html).

La migración 15 crea `catalogo` (`doc_id`, `archivo`, `sha256`, `razon_social`, `cuit`, `calificadora`,
`fecha`, `split`, `fuentes` como JSON) y `cnv_salteada` (`url`, `motivo`, `fecha`). `archivo` y `sha256` son
únicos. `split` admite `dev`, `test`, `holdout` y `produccion`. El índice `catalogo_emisor_fecha` agrupa las
fechas por CUIT. Con el catálogo vacío, `oversaight cargar --catalogo` restaura los CSV `data/corpus/manifest.csv`
y `data/corpus/cnv_salteadas.csv`. La migración 16 enlaza `informe.doc_id` al catálogo cargado y verifica las
claves foráneas antes de confirmar. `extraer --force` reemplaza la extracción y conserva la fila del catálogo.
`oversaight exportar --catalogo` regenera ambos CSV desde la base. Las lecturas del catálogo (la fila de un
`doc_id`, el PDF de cada uno, las URL vistas y los `doc_id` ocultos según el entorno) están en `base/catalogo.py`,
aparte de `base/leer.py`: deciden qué se extrae, y así un cambio en las consultas de la interfaz no reextrae.

## Grupos de tablas

| Grupo | Tablas | Qué guarda |
|---|---|---|
| Catálogo | `catalogo`, `cnv_salteada` | Los informes descargados, sus particiones y fuentes, y las URL salteadas |
| Registro final | `emisor`, `informe`, `hecho`, `nota`, `factor` | Los datos aprobados: lo que no está `pendiente`, de un informe aprobado |
| Staging | `pendiente`, `decision`, `autonomia_baja` | Lo que espera a un agente o a una persona, lo que la persona decidió y las bajadas automáticas de autonomía |
| Texto | `fragmento`, `fragmento_fts` | El texto narrativo por sección, con búsqueda FTS5 |
| Monitoreo | `monitoreo`, `monitoreo_causa` | Cada ejecución de `oversaight monitorear`, con o sin alerta, y sus causas |
| Completado | `propuesta_llm` | Cada propuesta de `oversaight completar`, de solo alta, que sobrevive al reproceso |

```mermaid
erDiagram
    catalogo ||--o| informe : "doc_id"
    emisor ||--o{ informe : "cuit"
    informe ||--o{ hecho : "doc_id (cascada)"
    informe ||--o{ nota : "doc_id (cascada)"
    informe ||--o{ factor : "doc_id (cascada)"
    informe ||--o{ pendiente : "doc_id (cascada)"
    informe ||--o{ fragmento : "doc_id (cascada)"
    fragmento ||..|| fragmento_fts : "rowid = id"
    hecho |o..o{ decision : "doc_id + clave"
    nota |o..o{ decision : "doc_id + clave"
    factor |o..o{ decision : "doc_id + clave"
    pendiente |o..o{ decision : "doc_id + clave"
    informe |o..o{ monitoreo : "doc_id"
    informe |o..o{ propuesta_llm : "doc_id"
    monitoreo ||--o{ monitoreo_causa : "monitoreo_id (cascada)"

    catalogo {
        TEXT doc_id PK
        TEXT archivo UK
        TEXT sha256 UK
        TEXT split
        TEXT fuentes "JSON"
    }
    cnv_salteada {
        TEXT url PK
        TEXT motivo
        TEXT fecha
    }
    emisor {
        TEXT cuit PK
        TEXT nombre
    }
    informe {
        TEXT doc_id PK,FK
        TEXT cuit FK "NULL con sin_cuit"
        TEXT sha256 UK
        TEXT fecha_publicacion
        TEXT estado "aprobado | pendiente"
    }
    hecho {
        INTEGER id PK
        TEXT doc_id FK
        TEXT clave "UNIQUE con doc_id"
    }
    nota {
        INTEGER id PK
        TEXT doc_id FK
        TEXT clave "UNIQUE con doc_id"
    }
    factor {
        INTEGER id PK
        TEXT doc_id FK
        TEXT clave "UNIQUE con doc_id"
    }
    pendiente {
        INTEGER id PK
        TEXT doc_id FK
        TEXT clave
        TEXT tipo_dato "informe | metrica | nota | factor"
    }
    decision {
        INTEGER id PK
        TEXT doc_id "sin FK"
        TEXT clave "sin FK"
        TEXT decision "confirmar | corregir | no_esta | resolver_duplicado"
    }
    fragmento {
        INTEGER id PK
        TEXT doc_id FK
        INTEGER orden "UNIQUE con doc_id"
        TEXT categoria
        TEXT seccion_padre
        TEXT rotulo
    }
    fragmento_fts {
        INTEGER rowid "= fragmento.id"
        TEXT seccion
        TEXT texto
    }
    monitoreo {
        INTEGER id PK
        TEXT run_id "UNIQUE con doc_id"
        TEXT doc_id "sin FK"
        TEXT motivo
        TEXT comparaciones "JSON"
    }
    monitoreo_causa {
        INTEGER id PK
        INTEGER monitoreo_id FK
        INTEGER aceptada "UNIQUE con monitoreo_id y orden"
        INTEGER orden
    }
    autonomia_baja {
        INTEGER id PK
        TEXT grupo
        TEXT version
        TEXT alarma "B | C"
        TEXT fecha
        TEXT run_id
    }
```

- **Línea continua:** clave foránea. Las cinco que salen de `informe` son `ON DELETE CASCADE`: se borran con el
  informe.
- **Línea punteada:** sin clave foránea. `decision` se liga por `(doc_id, clave)` con `hecho`, `nota`, `factor` o
  `pendiente`, y sobrevive al reproceso; `monitoreo` se liga a `informe` por `doc_id`, y también sobrevive; `fragmento_fts` es una tabla virtual FTS5 cuyo `rowid` es `fragmento.id`.
- El diagrama muestra solo las claves y algunas columnas de referencia; el detalle está en [Tablas](#tablas).

## Cómo se escribe un informe

Con la extracción, el documento y la confianza del `Paquete`, `base.escribir.preparar` arma las filas del
informe. `guardar_filas` las escribe en una transacción que borra la fila de `informe` y vuelve a insertar
sus hechos, notas, factores, pendientes y fragmentos después del borrado en cascada. Si falla, hace `ROLLBACK`.
`base.escribir.guardar` reúne ambos pasos para quienes ya trabajan en el principal.
`decision` nunca se toca: las vistas la vuelven a aplicar por la clave natural.

1. **Estado del informe.** Queda `aprobado` si no tiene ninguna de estas señales; si no, `pendiente`:

   | Señal | Cuándo |
   |---|---|
   | `sin_extraccion` | No hay extracción para el informe |
   | `sin_cuit` | La fila de `catalogo` no trae el CUIT del `doc_id` |
   | `cuit_invalido` | El CUIT no tiene 11 dígitos o falla el dígito verificador |
   | `sin_fecha` | Ni el informe ni el `doc_id` dan una fecha |
   | `fecha_invalida` | La impresa o la del `doc_id` no existe en el calendario |
   | `fecha_no_coincide` | La fecha impresa no es la del `doc_id`: se publica con la del `doc_id` |
   | las de `report.revision.senales` | Las que dejó la extracción en el informe (p. ej. `informe_sin_emisor`) |

   La fecha del `doc_id` es la del final: `-AAAAMMDD` o `_AAAA-MM-DD`.
2. **Reparto de cada dato.** El router (`router.decidir`) reparte cada métrica, nota o factor: si aprueba, va al
   registro final (`hecho`, `nota`, `factor` con `estado_revision = 'automatico'` si venía `pendiente`); si va a
   revisión o bloquea, entra a `pendiente` con sus señales, `motivo`, `grupo` y `version`. Un factor sin categoría
   o polaridad (empate entre lecturas del LLM) va siempre a `pendiente`: `factor` las exige.
3. **Claves repetidas.** Dos métricas consistentes en distintas tablas (`ratios.derivados.claves_resueltas`: una vez por tabla y `consistente` en cada par, como `comparar_dos_tablas`) se resuelven al escribir en SQLite dejando únicamente la de mayor precisión (menor unidad del último dígito en su escala base, manteniendo intacta la extracción cruda en `predictions/`). Dos datos con la misma clave que dicen lo mismo (`claves.contenido`: valor, tipo y escala; o nota, perspectiva y acción) se guardan una vez. Si dicen otra cosa, los dos van a `pendiente` con la señal `clave_repetida`.
4. **Informe pendiente.** Además de sus datos, deja una fila en `pendiente` con `tipo_dato = 'informe'`,
   `clave = 'informe'`, `ruta = 'report'` y sus señales.
5. **Fragmentos.** Se arman siempre, también para un informe pendiente (`base.fragmentos`).

## Clave natural (`base/claves.py`)

Identifica un dato dentro de su informe sin depender del orden ni de la página, que cambian al reprocesar. Es
texto con partes separadas por `|` (una parte `NULL` queda vacía):

| Dato | Formato | Ejemplo |
|---|---|---|
| Informe | `informe` | `informe` |
| Métrica | `metrica\|indicador\|cierre o encabezado\|meses\|tipo\|moneda\|base` | `metrica\|ebitda\|2023-12\|12\|fiscal_year\|ARS\|` |
| Nota | `nota\|instrumento\|tipo de instrumento\|alcance de moneda` | `nota\|Emisor de largo plazo\|issuer_long_term\|local` |
| Factor | `factor\|tipo\|categoría\|12 primeros caracteres del sha256 del enunciado` | `factor\|rating_driver\|rentabilidad_flujos\|3f9a…` |

El período de la métrica es `period_end` y, si no hay, el encabezado tal como figura (`period_raw`).

## Tablas

Convenciones: los decimales van en `TEXT` (el `Decimal` canónico, nunca `REAL`) y se leen como `Decimal`; las
fechas, en ISO; `NULL` es «el informe no lo dice», nunca cero. Los JSON van en `TEXT`. Los valores con lista
cerrada tienen su `CHECK`, con el vocabulario del contrato del sistema (`backend/src/oversaight/schema.py`).

### `emisor`

| Columna | Tipo | Qué guarda |
|---|---|---|
| `cuit` | TEXT PK | CUIT del catálogo, 11 dígitos |
| `nombre` | TEXT | Razón social impresa en el último informe cargado que la traía |

### `informe`

Una fila por informe (`doc_id` = `CUIT-EMISOR-CAL-AAAAMMDD`). Índice `informe_emisor_fecha (cuit, fecha_publicacion)`.

| Columna | Tipo | Qué guarda | Sale de |
|---|---|---|---|
| `doc_id` | TEXT PK → `catalogo` | Identificador del informe | catálogo |
| `sha256` | TEXT NOT NULL UNIQUE | Hash del PDF | manifest de la ingesta |
| `cuit` | TEXT → `emisor` | CUIT del emisor; `NULL` con `sin_cuit` | catálogo |
| `calificadora` | TEXT | `FIX SCR`, `Moody's Local AR`, `UNTREF ACR UP` u `Otra` | `report.agency` |
| `tipo` | TEXT | Tipo de informe tal como figura | `report.report_type` |
| `nombre_impreso` | TEXT | Razón social tal como figura | `report.issuer_name` |
| `fecha_publicacion` | TEXT | Fecha validada (ver señales); la que usan las lecturas | impresa o `doc_id` |
| `fecha_impresa` | TEXT | La que leyeron las reglas, sin validar | `report.report_date` |
| `incorporado_en` | TEXT NOT NULL | Cuándo entró a la base (ISO, segundos) | reloj |
| `estado` | TEXT NOT NULL | `aprobado` o `pendiente` | señales |
| `senales` | TEXT NOT NULL | JSON: lista de señales del informe (`[]` si aprobado) | señales |
| `run_id` | TEXT NOT NULL | Corrida que lo escribió | corrida |
| `config_hash` | TEXT NOT NULL | Hash de la configuración de la ingesta | manifest de la ingesta |
| `schema_version` | TEXT | Versión del contrato (`0.2`); `NULL` sin extracción | extracción |

### `hecho`, `nota` y `factor` (registro final)

Las tres tienen `id INTEGER PK`, `doc_id` (→ `informe`, en cascada), `clave` (`UNIQUE (doc_id, clave)`) y estas
columnas comunes, que salen de la primera evidencia del dato:

| Columna común | Qué guarda | Sale de |
|---|---|---|
| `metodo_extraccion` | `regla`, `llm` o `humano`; `NULL` si se desconoce | `metodo_extraccion` |
| `estado_revision` | `automatico`, `corregido` o `confirmado` (`automatico` si no hay `revision`) | `revision.estado` |
| `pagina` | Página del PDF (1 = primera) | `evidence[0].page` |
| `cita` | Cita literal de esa página | `evidence[0].quote` |
| `bloque_ref` | `self_ref` de Docling («#/texts/12») | `evidence[0].bloque_ref` |
| `evidencia` | JSON: la lista completa de evidencias, con tabla, fila, columna y `bbox` | `evidence` |

**`hecho`**: una métrica para un período.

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

**`nota`**: una calificación de un instrumento.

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

**`factor`**: un factor cualitativo aprobado (las propuestas de `completar` entran primero a `pendiente`).

| Columna | Qué guarda | Sale de |
|---|---|---|
| `tipo` | `rating_driver`, `upgrade_trigger` o `downgrade_trigger` | `kind` |
| `categoria` | Categoría de `catalog.FACTOR_CATEGORIES` | `category` |
| `polaridad` | `positive`, `negative` o `mixed` | `polarity` |
| `enunciado` | Síntesis del factor | `statement` |
| `origen` | `extracted`, `derived` o `inferred` | `origin` |

### `pendiente` (staging)

Lo que no entró al registro final: datos pendientes o repetidos, todos los datos de un informe pendiente y la fila
del informe mismo. Se borra con el informe. Índice `pendiente_dato (doc_id, clave)`.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | |
| `doc_id` | TEXT NOT NULL → `informe` | |
| `clave` | TEXT NOT NULL | Clave natural (`informe` para la fila del informe; la del pedido, `null\|…`, en una fila `null`) |
| `tipo_dato` | TEXT NOT NULL | `informe`, `metrica`, `nota` o `factor` |
| `ruta` | TEXT NOT NULL | Dónde está en la extracción: `metrics[3]`, `ratings[0]`, `report`; `null:<campo>` en una fila `null` |
| `dato` | TEXT NOT NULL | JSON: el objeto del contrato tal como salió (`null` si no hubo extracción) |
| `senales` | TEXT NOT NULL | JSON: las señales del dato, más `clave_repetida` si corresponde |
| `metodo_extraccion` | TEXT | `regla`, `llm` o `humano` |
| `pagina` | INTEGER | Página de la primera evidencia |
| `bloque_ref` | TEXT | `self_ref` de la primera evidencia |
| `run_id` | TEXT NOT NULL | Corrida que lo dejó |
| `confianza` | TEXT NOT NULL DEFAULT '{}' | JSON con `tipo_dato`, `senales`, `faltantes` para `cerrado_candidato`, `incidencias` y `puntaje` (migración 10) |
| `cerrado_candidato` | INTEGER | `1` si cumple las condiciones de candidato de D02, `0` si no (o si tiene `clave_repetida`), `NULL` sin evaluación de confianza (migración 10) |
| `puntaje` | REAL | Puntaje 0–1 para ordenar la cola según `config/sistema/confianza.yaml`; nunca se muestra en UI (migración 10) |
| `motivo` | TEXT | Motivo del router (`informe_pendiente`, `bloqueado`, `duplicado`, `duda_router`, `candidato_en_calibracion`, `auditoria_azar`, `muestra_null`, `llm_agotado`; migración 11) |
| `grupo` | TEXT | Grupo `calificadora · tipo_dato · origen` con que se decidió (migración 11) |
| `version` | TEXT | Versión compuesta del dato del LLM (`propuesta_llm.version|perfil ...|respondio ...`; migración 11) |

Las señales de un dato son las de la extracción (`SPECS.md`, «Construir»: `periodo_sin_cierre`,
`monto_sin_escala`, `nota_sin_instrumento`, `nota_fuera_de_escala`…) más `clave_repetida`. Un dato de un informe
pendiente puede tener la lista vacía: está acá porque su informe no se aprobó.

**Filas `null`.** Cada `null` de un dato entero (`metrics.<id>`, `ratings`, `factores`) que `router.decidir_null`
manda a revisar (`muestra_null`, `llm_agotado`) deja una fila, sin migración: `dato` lleva `clave`, `tipo`, `campo`
y `value` `null` (una métrica, también `metric` y `kind` del catálogo, para que `v_hecho_vigente` tenga concepto y
tipo al corregirla). Los `null` de atributos de una nota y del informe quedan solo en `propuesta_llm`.

**Orden de la cola.** `revision.listar_pendientes` va de menor a mayor `puntaje`, con lo que no tiene puntaje
primero; la UI no lo muestra.

### `decision` (staging, solo de alta)

Lo que decidió una persona sobre un dato o informe. Sin clave foránea: sobrevive al reproceso. Dos triggers rechazan
`UPDATE` y `DELETE`: para cambiar de opinión se agrega otra fila, y vale la de `id` mayor. Índice
`decision_dato (doc_id, clave, id)`. La escribe `oversaight.revision` (migración `0006_revision.sql`).

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | Orden de las decisiones |
| `doc_id`, `clave` | TEXT NOT NULL | El dato decidido (`'informe'`, `metrica\|…`, `nota\|…`, `factor\|…`) |
| `decision` | TEXT NOT NULL | `confirmar`, `corregir`, `no_esta` o `resolver_duplicado` |
| `valor_corregido` | TEXT | Valor corregido escalar (compatibilidad legado; en `no_esta` es `NULL`) |
| `campos_corregidos` | TEXT | JSON con todos los campos corregidos por campo; al confirmar arrastra la corrección previa |
| `valor_extraido` | TEXT | Valor escalar que vio el revisor |
| `snapshot_extraido` | TEXT | JSON con la foto completa del dato extraído al decidir: detecta `conflicto` tras reproceso |
| `senales_vistas` | TEXT NOT NULL | JSON con las señales activas al momento de revisar (por defecto `'[]'`) |
| `motivo`, `grupo`, `version` | TEXT | Copiados desde `pendiente` al registrar la decisión para el gate de autonomía (migración 11) |
| `revisor` | TEXT NOT NULL | Quién decidió; `calculadora` (reservado) en el recálculo de un derivado al decidir un operando (sin motivo ni señales: no es una etiqueta; su `campos_corregidos` puede llevar `estado_revision` `operando_sin_revisar`) |
| `revisado_en` | TEXT NOT NULL | Cuándo (ISO) |
| `duracion_seg` | INTEGER | Segundos invertidos en la decisión (`>= 0` o `NULL`) |
| `notas` | TEXT | Comentario libre |
| `ronda` | INTEGER NOT NULL DEFAULT 1 | `1` (decisión vigente) o `2` (re-auditoría a ciegas, `0014_reauditoria.sql`; nunca reemplaza ni entra al gate) |

### `autonomia_baja` (solo de alta)

Bajadas automáticas de `autonomous` a `calibration` disparadas por vigilancia (`vigilancia.py`, migración
`0012_vigilancia.sql`). Sin clave foránea a `informe`: sobrevive al reproceso. Dos triggers rechazan `UPDATE` y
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
`base.propuestas.guardar` en una transacción. Sin clave foránea a `informe`, como `decision`: reprocesar un informe
no la borra. Dos triggers rechazan `UPDATE` y `DELETE`. Índice `propuesta_llm_pedido (doc_id, clave, huella, id)`.

- `completar` pregunta solo los pedidos sin una fila con la misma `clave`, `huella` y `version`.
- `extraer`, `cargar` y `completar` ponen en el informe la última propuesta (la de `id` mayor) de cada pedido cuya
  `huella` sigue siendo la del pedido actual, de cualquier versión: el dato del LLM vuelve a `pendiente` con su
  marca, y las decisiones sobre él siguen aplicando por la clave natural del dato.
- `null_confirmado` y `llm_agotado` no dejan dato en el informe: solo están acá.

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

`cuit`, `calificadora` y las fechas repiten datos de `informe` a propósito: son la foto de lo que vio la
detección, porque el informe puede cambiar al reprocesarlo. `alerta` no es columna: la calculan las vistas.

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | |
| `run_id` | TEXT NOT NULL | La corrida de `monitorear` |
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
con los nombres de columna de `nota` (la nota del informe anterior va en `anterior.nota`, para no confundirla con
`nota.nota_anterior`, que es la que menciona el informe). Hoy `tipo` vale solo `nota`; D12 sumará otros tipos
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

El texto de la capa body de Docling por sección, sin tablas, furniture ni descargo legal. Cómo se arman, de
punta a punta (tipografía, secciones, categorías y búsqueda, con ejemplos): `SPECS.md`, «Texto narrativo»; el porqué de cada regla, explicado para una persona:
[`ingesta/README.md`](../ingesta/README.md).

| Columna | Tipo | Qué guarda |
|---|---|---|
| `id` | INTEGER PK | Es el `rowid` de `fragmento_fts` |
| `doc_id` | TEXT NOT NULL → `informe` | |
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
| `v_ultima_decision` | La última decisión de primera ronda (`ronda = 1`, `id` mayor) de cada `(doc_id, clave)` |
| `v_informe_estado` | Estado efectivo (`aprobado`, `confirmado`, `corregido`, `pendiente`, `excluido`), vigencia, conflicto y suma de `duracion_seg` por `doc_id` (tiempo humano en `decision`, solo `ronda = 1`, migración 14) |
| `v_informe_vigente` | Informes vigentes con `cuit`, `tipo`, `nombre_impreso` y `fecha_publicacion` resueltos por `decision` |
| `v_hecho_vigente` | Métricas vigentes (final sin `no_esta`, `pendiente` resueltas por una persona en ronda 1 (la `calculadora` sola no basta, migración 13; `ronda = 2` no cuenta, migración 14) o automáticas de informe vigente sin `bloquea` ni motivo distinto de `informe_pendiente`, y `resolver_duplicado`) aplicando todos los campos de `campos_corregidos`; con una decisión de la `calculadora`, el método queda el extraído y el estado, su marca o el que tenía |
| `v_nota_vigente` | Calificaciones vigentes aplicando todos los campos de `campos_corregidos` |
| `v_factor_vigente` | Factores cualitativos vigentes aplicando todos los campos de `campos_corregidos` (`tipo`, `categoria`, `polaridad`, `enunciado`, `pagina`, `cita`) |
| `v_pendiente_estado` | Ítems en `pendiente` enriquecidos con estado efectivo del informe, última decisión de ronda 1 (`accion_humana` solo si hay una humana de `ronda = 1`, migraciones 13 y 14), `conflicto`, `confianza`, `cerrado_candidato`, `puntaje`, `motivo`, `grupo` y `version` |
| `v_historial_notas` | Una fila por nota de un informe aprobado, con CUIT, calificadora y fecha. No aplica decisiones |
| `v_ultimo_monitoreo` | La última ejecución del monitoreo de cada `doc_id` (por `ejecutado_en` y después por `id`), con `alerta` (1 si algún elemento de `comparaciones` bajó) y `notches_max` |
| `v_alerta` | Las de `v_ultimo_monitoreo` con `alerta = 1`: una fila por informe |

En `v_hecho_vigente`, `v_nota_vigente` y `v_factor_vigente`:
- los campos corregidos en `campos_corregidos` (o `valor_corregido` legado) reemplazan a los extraídos;
- `estado_revision` pasa a `corregido` o `confirmado` según la decisión;
- `metodo_extraccion` pasa a `humano` con `corregir` / `resolver_duplicado` (o al confirmar una corrección previa);
- con una decisión de la `calculadora` (`v_hecho_vigente`), el método queda el extraído y `estado_revision` toma
  `operando_sin_revisar` si la decisión lo marca, o el que el dato tenía;
- `conflicto` es 1 si hay decisión y el `snapshot_extraido` (o `valor_extraido` legado) ya no coincide tras reprocesar.

Las vistas no filtran por informe vigente: eso lo hace `base.leer`, que las cruza con `v_informe_vigente`.

## Lecturas (`base/leer.py`)

Por la conexión de solo lectura, por CUIT y con fecha de corte: solo ven informes vigentes publicados **antes** de
esa fecha.
- `hechos(conexion, cuit, fecha_corte, calificadora=None)`: filas de `v_hecho_vigente` con `cuit`,
  `calificadora` y `fecha_publicacion`, y `valor` como `Decimal`.
- `buscar(conexion, texto, cuit, fecha_corte, categoria=None)`: hasta 10 fragmentos con todas las palabras
  (cada una como frase FTS5, nunca como sintaxis), ordenados por `bm25` (el título pesa el doble), con un
  `extracto`. Sin categoría saltea el texto fijo (`metodologia_glosario` y `administrativo`).
- `alertas(conexion, cuit=None, calificadora=None)`: las filas de `v_alerta`, con el nombre del emisor y `bajas`,
  las comparaciones que bajaron. `causas(conexion, monitoreo_id)`: las causas aceptadas de una ejecución, en su
  orden. No filtran el holdout: fuera de producción lo hace `revision.listar_alertas`.

## Consultas de ejemplo

```sql
-- Alertas vigentes: cada nota que bajó, con su alcance y sus notches.
SELECT a.doc_id, a.calificadora, c.value ->> '$.alcance_moneda' AS alcance,
       c.value ->> '$.anterior.nota' AS antes, c.value ->> '$.nueva.nota' AS ahora, c.value ->> '$.notches'
FROM v_alerta a, json_each(a.comparaciones) c WHERE c.value ->> '$.notches' > 0;

-- Cuántos informes hay por estado y por qué quedaron pendientes.
SELECT estado, senales, COUNT(*) FROM informe GROUP BY estado, senales ORDER BY 3 DESC;

-- Serie de EBITDA anual de un emisor, con decisiones aplicadas.
SELECT i.fecha_publicacion, h.fecha_cierre, h.valor, h.moneda, h.escala, h.pagina
FROM v_hecho_vigente h JOIN v_informe_vigente i USING (doc_id)
WHERE i.cuit = ? AND h.concepto = 'ebitda' AND h.tipo_periodo = 'fiscal_year'
ORDER BY i.fecha_publicacion, h.fecha_cierre;

-- Lo que espera revisión, por señal.
SELECT s.value AS senal, COUNT(*) FROM pendiente p, json_each(p.senales) s GROUP BY 1 ORDER BY 2 DESC;
```
