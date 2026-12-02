# D0l · El catálogo de informes en la base

- **Archivos:**
  - `backend/src/oversaight/base/migraciones/0015_catalogo.sql` (tablas `catalogo` y `cnv_salteada`) y
    `0016_…` (rearma `informe` con la clave foránea a `catalogo`; decisión 12 y Pregunta 2);
  - `backend/src/oversaight/base/__init__.py` (`migrar`: el rearmado de `informe` con las claves foráneas apagadas
    fuera de la transacción, y el error claro sin base o sin migrar; decisiones 12 y 15);
  - `backend/src/oversaight/base/escribir.py` (alta de filas del catálogo y de salteadas; el CUIT de `informe` sale
    de la tabla) y `base/leer.py` (el catálogo, la fila de un `doc_id`, las particiones, las fuentes vistas y los
    `doc_id` a ocultar según el entorno; decisión 20);
  - `backend/src/oversaight/base/respaldo.py` (importar y exportar los dos CSV);
  - `backend/src/oversaight/rutas.py` (salen `catalogo`, `_fila`, `cuit`, `particion` y `particiones`, que leen el
    CSV; entra la lectura de `OVERSAIGHT_ENTORNO`, decisión 20);
  - `backend/src/oversaight/descarga.py` (`Catalogo` lee y escribe las tablas, la regla de partición nueva de la
    decisión 19 y, al final, regenera los CSV);
  - `backend/src/oversaight/cli.py` (`descargar`, `ingestar`, `extraer`, `monitorear` con el entorno,
    `cargar --catalogo` y `exportar --catalogo`);
  - los lectores del holdout: `revision/particion.py`, `router.py` (`_holdout_json`), `vigilancia.py`
    (`_holdout_set`) y `evaluacion/dataset.py`; si 12b-D0m se cierra antes, también
    `monitoreo/evaluacion/casos.py` (decisión 18);
  - `frontend/app.py` (`AVISO_HOLDOUT`);
  - `compose.yaml` (`OVERSAIGHT_ENTORNO=produccion` en `ui` y `tareas`; decisión 20), `deploy/desplegar.sh` (carga
    del catálogo antes de migrar y reextraer; decisión 14), `deploy/rutas-extraccion.txt` (`base/leer.py`; decisión
    16) y `backend/tests/test_rutas_despliegue.py`;
  - las fixtures y tests que hoy escriben `data/corpus/manifest.csv`: `gt_falso.py`, `monitoreo_falso.py`,
    `base_falsa.py`, `test_cargar.py`, `test_ingestar.py`, `test_descargar.py`, `test_descarga.py`,
    `test_extraer.py`, `test_evaluar.py`, `test_evaluacion.py`, `test_completar.py`, `test_completar_factores.py`,
    `test_confianza_flujo.py`, `test_hitl_flujo.py`, `test_ui_smoke.py`, `test_revision.py`, `test_reauditoria.py`,
    `test_nota_emisor.py`, `test_base.py`, `test_router.py`, `test_router_flujo.py`, `test_vigilancia.py` y
    `test_vigilancia_flujo.py`; tests unitarios y de funcionamiento nuevos;
  - `backend/src/oversaight/base/README.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `AGENTS.md`,
    `README.md`, `deploy/README.md`, `docs/particion.md` y `docs/abierto.md`.
- **Depende de:** D0f (descarga y catálogo), D0g (partición), D07a (base SQLite), D06 (revisión), D0e
  (evaluación), D0j (migración 7), D0k (deploy que reextrae), D03 y D03b (router y vigilancia, que excluyen el
  holdout).
- **Va después de:** 08c2-D05b. Escrita el 2026-11-29 como 03n; reordenada el 2026-12-01 antes de D07, porque las
  dos rearman la tabla `informe`. Puesta al día el 2026-12-02 (decisiones 19 a 23).
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que el catálogo del sistema (los informes descargados, con su PDF, hash, emisor, calificadora, fecha, fuentes y
partición) y las presentaciones salteadas de la CNV sean tablas de la base SQLite, y que todo el sistema los lea
de ahí: `descargar`, `ingestar`, `extraer`, `monitorear`, `evaluar`, la revisión, el router, la vigilancia y la
interfaz web. La base manda. `data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv` quedan como respaldo: se
regeneran desde la base y, si la base se pierde, se restauran a una base vacía. La base que manda es la del
servidor (decisión 13): una base local es una copia.

Y que el holdout deje de tapar la operación: es un conjunto fijo de 39 informes que se oculta solo fuera de
producción (decisiones 19 y 20). En producción se ve todo, porque las alertas comparan cada informe con el anterior
del mismo emisor.

Resultado esperado a primera vista: sobre una base sin catálogo, `oversaight cargar --catalogo` deja 2672 filas en
`catalogo` y las salteadas en `cnv_salteada`. Después, `extraer --doc <doc_id>` toma el PDF y el CUIT de la tabla,
`extraer --all` recorre el catálogo entero, y `exportar --catalogo` regenera los dos CSV. Los informes posteriores
al 2026-05-01 son `produccion`, salvo los 39 del holdout. La interfaz sin `OVERSAIGHT_ENTORNO` oculta esos 39; con
`OVERSAIGHT_ENTORNO=produccion` (el servidor) muestra todo.

## Revisión previa

Decisiones de la persona (2026-11-29, antes de escribir la spec):
1. **Solo el catálogo del sistema.** `data/experimentos/corpus/manifest.csv` no cambia: es de los experimentos
   congelados.
2. **Sin controles extra sobre la partición.** `split` es una columna con `CHECK` del vocabulario
   (`dev`, `test`, `holdout`, `produccion`; el último, por la decisión 19), sin triggers de solo alta ni tabla de
   historia.
3. **Manda la tabla.** Los CSV son un respaldo que se regenera desde la base. No se editan a mano.
4. **Restaurar es cargar una base vacía.** `cargar --catalogo` lee los CSV de respaldo y solo escribe si
   `catalogo` está vacía; si ya tiene filas, falla sin escribir nada. Es la carga inicial y la recuperación si la
   base se pierde. No hay fusión ni actualización fila por fila.
5. **Clave foránea:** `informe.doc_id` → `catalogo (doc_id)`. `extraer --force` borra `informe`, no `catalogo`.
6. **Las presentaciones salteadas también van a la base** (`cnv_salteada`), con su CSV de respaldo.
7. **Todos leen de la base,** `evaluar` incluido. Ningún módulo del sistema abre los CSV salvo `cargar --catalogo`
   (los lee) y la exportación (los escribe).
8. **Sin catálogo, se falla.** Con `catalogo` vacía, todo comando que lo lee sale con error y el mensaje nombra
   `cargar --catalogo`.
9. **Es una spec propia**, no un ajuste de otra.
10. **Columnas sin uso:** `lote`, `paginas`, `capa_texto` y `report_type` no pasan a la tabla, y desaparecen del
    CSV regenerado. `cargar --catalogo` las ignora al leer el CSV de hoy.
11. ~~`extraer --all` nunca recorre el holdout; `extraer --holdout` aparte.~~ Reemplazada por la decisión 21.

Decisiones de la revisión del PR #27 (2026-11-30; ya decididas, se implementan así):

12. **La migración no pierde datos ni falla sobre una base con informes.** El precedente de la 0006 no sirve:
    `decision` no tenía hijas, e `informe` tiene cinco con `ON DELETE CASCADE` (`hecho`, `nota`, `factor`,
    `pendiente` y `fragmento`, con sus triggers FTS) y siete vistas que dependen de ella. Cada conexión prende
    `PRAGMA foreign_keys = ON`, y `migrar` corre cada script dentro de `BEGIN IMMEDIATE`, donde ese PRAGMA no tiene
    efecto. Así, el `INSERT … SELECT` a la tabla nueva falla con `catalogo` vacía y, si se llegara al
    `DROP TABLE informe`, borraría en cascada todo lo extraído. Lo que tiene que cumplir el rearmado:
    - las claves foráneas se apagan antes del `BEGIN` (un caso de `migrar` para esa migración) y se corre
      `PRAGMA foreign_key_check` antes del `COMMIT`: si hay filas huérfanas, rollback y error;
    - las siete vistas y el índice `informe_emisor_fecha` se borran y se recrean, cada una en su última versión
      (revisado el 2026-12-02): `v_informe_estado`, `v_hecho_vigente` y `v_pendiente_estado` de
      `0014_reauditoria.sql`; `v_nota_vigente` y `v_factor_vigente` de `0011_router.sql`; `v_informe_vigente` de
      `0006_revision.sql`; `v_historial_notas` de `0001_registro.sql`. Las que se apoyan en ellas
      (`v_alerta`, `v_ultimo_monitoreo`, `v_ultima_decision`) se comprueban con el criterio 12;
    - la clave de `informe` a `catalogo` se impone solo con el catálogo cargado (Pregunta 2).
13. **La base del servidor manda.** Es la que alimenta `descargar` (servicio `tareas`) y la que lee la interfaz web.
    Una base local es una copia bajada con «Descargar base»: lo que se cambie en ella no vuelve al servidor. Un
    cambio de esquema llega al servidor como migración en un merge a `main`; un cambio de datos del catálogo, como un
    comando o una migración, nunca editando una copia. `descargar` en una máquina local escribe en su propia base
    y solo sirve para probar: la Verificación lo corre sobre una `OVERSAIGHT_BASE` descartable.
14. **El deploy carga el catálogo.** Antes de que la web o `extraer --all --force` migren, si `catalogo` está vacía
    (o la tabla no existe), `desplegar.sh` corre `cargar --catalogo` con los CSV de `/srv/oversaight-datos/data/corpus/`.
    El primer deploy con esta spec termina en `ok` y la web queda arriba. Hoy la web migra sola al arrancar
    (`frontend/componentes/estado.py`), y `base/migraciones/` está en `deploy/rutas-extraccion.txt`: sin este paso,
    el merge deja el registro en `fallida` y la interfaz caída.
15. **Error claro sin base o sin migrar,** no solo con `catalogo` vacía (amplía la decisión 8). Hoy la lectura abre
    con `mode=ro` (sin archivo: «unable to open database file») y `ingestar`, `descargar`, `evaluar` y `monitorear`
    no migran (con una base v14: «no such table: catalogo»). Desde esta spec esos cuatro comandos abren la base: sin
    archivo o con una versión menor, el mensaje nombra `cargar --catalogo` o la migración que falta.
16. **`base/leer.py` va a `deploy/rutas-extraccion.txt`:** decide qué `doc_id` toma `extraer` y el CUIT que se
    escribe en `informe`. Se revisan las raíces de `test_rutas_despliegue.py` y el motivo de la excepción `rutas`
    («dónde están las carpetas y el catálogo»), que deja de ser cierto.
17. **03l está cerrada:** la migración 7 está en `main`. Las migraciones de esta spec son la 0015 y la 0016 (la 0008
    a la 0014 ya las usaron D01b, D04, D02, D03, D03b, D05 y D05b).
18. **Orden con 12b-D0m.** Si 12b-D0m se cierra antes, `monitoreo/evaluacion/casos.py` lee el catálogo del CSV y esta spec
    lo pasa a la tabla, como a `evaluacion/dataset.py`.

Decisiones de la persona sobre el holdout (2026-12-02; contrastadas con prácticas de evaluación: el holdout es un
conjunto fijo que se mide una vez; el monitoreo en producción es la auditoría al azar y el acuerdo entre revisores
de D03b y D05b):

19. **El holdout son los 39 informes sorteados de `docs/particion.md`,** no «todo desde el 2026-05-01». Lo demás
    posterior al corte, y lo nuevo que baje `descargar`, es `produccion`: se ve, se revisa y se monitorea, pero no
    se mide (`evaluar` sigue con `dev` y `test`). `descargar` nunca asigna `holdout`: un informe desde
    `HOLDOUT_DESDE` es `produccion`; uno anterior toma el `split` de su emisor, y `produccion` si el emisor es nuevo.
    El agente sigue ajustando solo con `dev` (`docs/particion.md`).
20. **El entorno decide si se oculta el holdout.** Con `OVERSAIGHT_ENTORNO=produccion` (en `compose.yaml`, servicios
    `ui` y `tareas`), nada se oculta: la revisión, el router, la vigilancia, `monitorear` y la interfaz ven todo, y
    las alertas tienen todos los informes de cada emisor. Sin la variable (desarrollo, una copia bajada, una máquina
    nueva), se ocultan los `doc_id` con `split = holdout`, como hoy. Una sola función de `base/leer.py` devuelve los
    `doc_id` a ocultar (vacía en producción), y la usan `revision.particion`, `router._holdout_json`,
    `vigilancia._holdout_set` y el chequeo de `monitorear` (hoy en `cli.py`, «es del holdout, que no se usa»).
    `AVISO_HOLDOUT` de `frontend/app.py` se ajusta: la base bajada del servidor trae los 39.
21. **`extraer --all` extrae el catálogo entero, como hoy,** holdout incluido, e `ingestar --all` lo convierte.
    Procesar no es mirar, y producción necesita todo extraído para las alertas. No hay `--holdout`, y `--doc` no
    rechaza un `doc_id` por su partición.
22. **Anclaje:** quien anota el holdout no abre esos 39 en producción (revisión ni alertas) hasta terminar de
    anotarlos «de cero, desde el PDF». Va escrito en `docs/particion.md`, sin código.
23. **La base de pruebas en el servidor no es de esta spec.** La idea de la persona: dos bases en el servidor, la de
    producción y una de pruebas que se regenera como copia de la otra, separadas en la interfaz y con acceso propio.
    Con la decisión 20 es la misma aplicación con `OVERSAIGHT_BASE` apuntando a la copia y sin `OVERSAIGHT_ENTORNO`.
    Queda en `docs/abierto.md` como spec por escribir.

Lo que se averiguó para el plan (2026-11-29):
- `lote`, `paginas` y `capa_texto` vienen del manifest de experimentos. `lote` dice de qué tanda salió el informe
  (`grupo`: los 9 de EXP-001; `LOTE_1` y `LOTE_2`: el resto de los 126; `LOTE_3`: los 1989 que se sumaron con un
  script temporal). `paginas` y `capa_texto` (`SI`/`NO`) son de esos 2115. Los 557 que bajó `descargar` las tienen
  vacías. Ningún módulo del sistema las lee: solo `test_descargar.py` las escribe vacías. Experimentos usa las
  suyas, de su propio manifest.
- `report_type` está vacío en 2546 de 2672 filas, y el sistema no lo lee: el tipo de informe lo extraen las reglas
  (`extraccion/campos.py`).
- `issuer` es la razón social de la CNV. `report_date` lo usa `descarga.Catalogo` para la partición. `agency`, para
  el nombre del PDF cuando dos calificadoras publican el mismo día.
- (2026-12-02) Leen la partición del CSV, además de los de 2026-11-29: `router.py` y `vigilancia.py`
  (`rutas.particiones()`), y unos veinte tests y fixtures (ver Archivos).

Pregunta para el plan (la decide la persona; al lado, la propuesta):
1. **Nombres.** Propuesta: en castellano, como el resto de la base: `doc_id`, `archivo`, `sha256`,
   `razon_social`, `cuit`, `calificadora`, `fecha`, `split` y `fuentes` (JSON con la lista de URL; hoy van
   separadas por espacio). El CSV de respaldo conserva los encabezados actuales, para que `cargar --catalogo` lea
   el CSV de hoy.
2. **Cómo se impone la clave foránea con el catálogo cargado** (decisión 12). Propuesta: dos migraciones. La 0015
   crea `catalogo` y `cnv_salteada`. La 0016 rearma `informe` con la clave, y `migrar` la aplica solo si `catalogo`
   tiene filas; si está vacía, se detiene en la 15 con el error que nombra `cargar --catalogo`. Con la decisión 14,
   en el servidor la 0016 se aplica en el mismo deploy.

Incongruencias a revisar:
1. `README.md` de la base dice que la base es derivada y se rearma desde `runs/`. `catalogo` y `cnv_salteada` no
   salen de `runs/`: son la fuente, y se restauran desde los CSV de respaldo. Hay que decirlo así, como se dijo de
   `monitoreo` y de `decision`.
2. `test_repo_rules.py` lee `data/corpus/manifest.csv` para comprobar que ningún `doc_id` concreto quede en el
   código. Es un control del repo, no del sistema: sigue sobre el CSV de respaldo.
3. `descarga.Catalogo` calcula la partición de un informe nuevo con las filas que ya tiene. La regla cambia por la
   decisión 19 (`produccion` en vez de `holdout`), y además cambia de dónde lee las filas.
4. Hoy `evaluar` corre sin base. Desde esta spec necesita la base con el catálogo cargado.
5. `docs/abierto.md` («Servidor, informes nuevos») queda resuelta por las decisiones 19 a 21: se borra al cerrar.
6. `deploy/README.md` y `deploy/desplegar.sh` (`reextraer`) corren `ingestar --all` y `extraer --all --force` en
   el servidor: siguen recorriendo todo (decisión 21). `deploy/README.md` suma la variable de entorno.
7. Las correcciones de datos del catálogo anotadas en `docs/abierto.md` («Catálogo: …») siguen abiertas. Con esta
   spec se harían en la base, no en el CSV, pero no se hacen acá.
8. **Revisar antes del plan: la capa de `descarga`.** `ARCHITECTURE.md` la pone en la capa 2 y los `base.*` están
   en la 5: si `descarga.Catalogo` lee y escribe las tablas (Cambios 6), `test_capas_arquitectura` falla. La tabla
   de excepciones del sistema está vacía y «una excepción nueva se discute en su spec». Propuesta: subir `descarga`
   a una capa por encima de `base` (solo la importa `cli`), o que `cli` le pase lo leído y escriba lo nuevo. Se
   decide en la revisión previa del plan.
9. **Los CSV de hoy tienen `holdout` en todo lo posterior al corte.** Hay que pasarlos a `produccion`, salvo los 39,
   antes de la carga (Cambios 11), en el CSV local y en el del servidor.

## Cambios

1. **Migración `0015_catalogo.sql`** (`PRAGMA user_version = 15`, tablas `STRICT`):
   - `catalogo`, una fila por informe descargado: `doc_id` TEXT PK, `archivo` TEXT NOT NULL UNIQUE, `sha256` TEXT
     NOT NULL UNIQUE, `razon_social`, `cuit`, `calificadora`, `fecha` TEXT, `split` TEXT NOT NULL CHECK (`dev`,
     `test`, `holdout`, `produccion`) y `fuentes` TEXT NOT NULL DEFAULT `'[]'` CHECK (`json_valid`) (decisión 10).
     Índice `catalogo_emisor_fecha (cuit, fecha)`.
   - `cnv_salteada`: `url` TEXT PK, `motivo` TEXT NOT NULL, `fecha` TEXT NOT NULL.
   - `informe.doc_id` → `catalogo (doc_id)` (decisión 5), en la `0016`. SQLite no agrega claves foráneas a una
     tabla existente: se rearma `informe` con los requisitos de la decisión 12 y en el orden de la Pregunta 2.
2. **Escritura:** en `base/escribir.py`, el alta de un informe del catálogo, la suma de una URL a sus `fuentes` y
   el alta de una salteada.
3. **Lectura:** en `base/leer.py`, por la conexión de solo lectura: el PDF de cada `doc_id` (reemplaza
   `rutas.catalogo`), la fila de un `doc_id`, su CUIT y su `split`, el `split` de todos, las URL ya vistas (fuentes
   y salteadas) y los `doc_id` a ocultar (Cambios 9). Con `catalogo` vacía, error con el mensaje de la decisión 8.
   Salen de `rutas.py` las funciones que leen el CSV.
4. **Respaldo** (`base/respaldo.py`):
   - exportar: reescribe `data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv` desde las tablas, cada uno
     con temporal y reemplazo (un corte no lo deja a medias);
   - importar: lee los dos CSV y los escribe en una transacción, solo si `catalogo` está vacía (decisión 4). Un
     `doc_id`, un `archivo` o un `sha256` repetido, o un `split` fuera del vocabulario, hacen fallar todo sin
     escribir nada.
5. **CLI:** `cargar --catalogo` importa y `exportar --catalogo` exporta. Los dos escriben su resumen en
   `eventos.jsonl` y en la consola.
6. **`descargar`:** `descarga.Catalogo` lee las tablas y escribe cada informe nuevo, cada URL vista y cada
   salteada en la base, con la regla de partición de la decisión 19. Al terminar, exporta los dos CSV.
7. **Lectores:** `ingestar`, `extraer`, `monitorear`, `escribir.informe` (CUIT del emisor), `revision.particion`,
   `router`, `vigilancia` y `evaluacion.dataset` leen la tabla (decisión 7). `ingestar --all` y `extraer --all`
   siguen tomando todo el catálogo (decisión 21). `ingestar`, `descargar`, `evaluar` y `monitorear` abren la base,
   con el error de la decisión 15 si falta o no está migrada.
8. **Deploy** (decisión 14): `desplegar.sh` corre `cargar --catalogo` si `catalogo` está vacía, antes de
   `extraer --all --force` y antes de que la web migre. `base/leer.py` entra en `deploy/rutas-extraccion.txt`
   (decisión 16).
9. **Entorno** (decisión 20): `rutas` lee `OVERSAIGHT_ENTORNO`; `base/leer.py` da los `doc_id` a ocultar (los
   `holdout` sin la variable; ninguno con `produccion`), y los cuatro lectores del holdout la usan en lugar de
   filtrar `rutas.particiones()` cada uno. `compose.yaml` pone `OVERSAIGHT_ENTORNO=produccion` en `ui` y `tareas`.
   Un valor distinto de `produccion` o vacío es desarrollo.
10. **Tests:** las fixtures que escriben el CSV pasan a sembrar la tabla con la escritura del punto 2.
11. **Reclasificación** (decisión 19, incongruencia 9): un script de un solo uso, fuera del repo (`specs/README.md`),
    pasa a `produccion` las filas `holdout` del CSV que no están entre los 39 de `docs/particion.md`, y deja los 39
    en `holdout`. El agente lo corre sobre el CSV local antes de `cargar --catalogo`; la persona, sobre
    `/srv/oversaight-datos/data/corpus/manifest.csv` antes del primer deploy. Lo que hizo (cuántas filas por
    `split`) se anota en `CHANGELOG.md`.
12. **Documentación:** README de la base (tablas, diagrama, que `catalogo` y `cnv_salteada` son la fuente y se
    restauran desde los CSV), `ARCHITECTURE.md` (`base.escribir`, `base.leer`, `base.respaldo`, `rutas`, `descarga`,
    `cli`), `SPECS.md` (descarga, evaluación, revisión, holdout y entorno), la fila de catálogo de `DISTANCIA.md`,
    `AGENTS.md` (la fila de `data/corpus/manifest.csv`, los comandos y que el holdout se oculta fuera de producción,
    reemplazando texto), `README.md` (la variable), `deploy/README.md` (que la base del servidor manda, cómo la carga
    el deploy, la variable y que `extraer --all` recorre todo), `docs/particion.md` (el `split` vive en la base;
    holdout = los 39; `produccion`; el entorno; la regla de anclaje de la decisión 22) y `docs/abierto.md` (la
    entrada de la decisión 23 y el borrado de «Servidor, informes nuevos»).

## Criterios de aceptación

1. La migración 15 crea `catalogo` y `cnv_salteada` con sus claves, `UNIQUE`, `CHECK` (cuatro valores de `split`) e
   índice, y con la 16 un `informe` con un `doc_id` que no está en `catalogo` falla.
2. `cargar --catalogo` sobre CSV de fixture y una base vacía deja una fila por línea de cada CSV, con sus
   columnas. Correrlo otra vez falla sin escribir nada.
3. Un CSV con un `doc_id`, un `archivo` o un `sha256` repetido, o con un `split` fuera del vocabulario, falla y no
   deja filas.
4. `exportar --catalogo` regenera los dos CSV desde la base, y `cargar --catalogo` de esos CSV en otra base vacía
   deja las mismas filas.
5. `descargar` (con la CNV falsa de D0f) escribe el informe nuevo en la tabla con la partición de la decisión 19:
   `produccion` desde `HOLDOUT_DESDE` y para un emisor nuevo, la del emisor antes; nunca `holdout`. Una presentación
   ya vista suma su URL a `fuentes` sin fila nueva, y una salteada queda en `cnv_salteada`. Al terminar, los CSV
   coinciden con la base.
6. `ingestar`, `extraer`, `monitorear`, la revisión y `evaluar` funcionan con los CSV borrados y la tabla
   sembrada, y rechazan un `doc_id` que no está en la tabla.
7. Con `catalogo` vacía, sin el archivo de la base o con una base en una versión menor, esos comandos (también
   `ingestar`, `descargar` y `evaluar`) y la interfaz fallan, y el mensaje nombra `cargar --catalogo` o la migración
   que falta, sin un error crudo de SQLite.
8. Con un catálogo con informes `dev`, `test`, `holdout` y `produccion`: sin `OVERSAIGHT_ENTORNO`, la revisión, la
   interfaz, el router, la vigilancia y `monitorear` excluyen los `holdout` y ven los `produccion`; con
   `OVERSAIGHT_ENTORNO=produccion`, ven los cuatro. `evaluar` mide solo `dev` y `test` en los dos entornos.
9. `extraer --force` de un informe no borra su fila de `catalogo`.
10. `extraer --all` e `ingestar --all` recorren los cuatro grupos.
11. Funcionamiento: sobre una base vacía, `cargar --catalogo` de CSV de fixture, `ingestar` y `extraer` de un
    informe de prueba y la lectura de la revisión, sin que ningún paso abra los CSV después de la carga.
12. Migrar una base v14 con informes, hechos, notas, factores, pendientes, fragmentos, decisiones y monitoreo (y el
    catálogo cargado) conserva todas las filas, y las siete vistas (y `v_alerta`) devuelven lo mismo que antes. Sin
    catálogo, la migración no rearma `informe`, no borra nada y el error nombra `cargar --catalogo`.
13. `desplegar.sh`, sobre una base v14 sin catálogo y CSV de fixture, carga el catálogo, migra y reextrae: el
    registro queda en `ok`. `deploy/rutas-extraccion.txt` incluye `base/leer.py`, y `test_rutas_despliegue.py`
    pasa.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```

Antes de cargar, la reclasificación del CSV local (Cambios 11, la corre el agente): quedan 39 filas `holdout` y el
resto de lo posterior al corte en `produccion`.

Comandos de la persona (escriben la base local, que es una copia; `descargar` usa la red y corre sobre una base
descartable, decisión 13):

```powershell
uv run oversaight cargar --catalogo
uv run oversaight exportar --catalogo
uv run oversaight extraer --doc 30712156909-REFI-ML-20250717
uv run --no-sync streamlit run frontend/app.py
$env:OVERSAIGHT_BASE = "$env:TEMP\oversaight-prueba.sqlite"; uv run oversaight cargar --catalogo; uv run oversaight descargar
```

Salida esperada: la carga informa 2672 informes (39 `holdout`) y las salteadas; una segunda carga falla porque la
tabla ya tiene filas. La exportación deja los mismos informes, sin `lote`, `paginas`, `capa_texto` ni `report_type`.
`extraer` funciona como antes. La interfaz local muestra informes posteriores al corte y no los 39. `descargar` suma
lo nuevo a la base descartable como `produccion` y regenera los CSV.

En el servidor (la persona): antes del merge, la reclasificación sobre
`/srv/oversaight-datos/data/corpus/manifest.csv` (Cambios 11). El primer deploy después del merge deja
`runs/despliegue.json` con la reextracción en `ok`, y la web arriba con el catálogo cargado (decisión 14) y
mostrando informes posteriores al 2026-05-01, holdout incluido (decisión 20).

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en:
- que ningún módulo del sistema abra los CSV salvo `base.respaldo`;
- que todo lector del holdout pase por la función de Cambios 9: ninguno oculta datos con
  `OVERSAIGHT_ENTORNO=produccion` y ninguno muestra el holdout sin ella;
- que la migración y el deploy no pierdan filas ni dejen la web caída sobre una copia de la base real (decisiones 12
  y 14).

## Fuera de alcance

- `data/experimentos/corpus/manifest.csv` y todo el paquete de experimentos.
- Sacar los CSV de respaldo: quedan como recuperación de la base del servidor y como entrada del primer deploy.
- Llevar a la base del servidor lo que se escribe en una copia local (ejecuciones del monitoreo, catálogo): ver
  `docs/abierto.md`.
- Controles sobre cambios de partición (triggers, historia).
- La base de pruebas en el servidor, separada en la interfaz y con acceso propio (decisión 23).
- Medir el holdout: `evaluar --split` sigue con `dev`, `test` y `all`, y el holdout todavía no tiene ground
  truth (`docs/particion.md`).
- Las correcciones de datos del catálogo anotadas en `docs/abierto.md`.
