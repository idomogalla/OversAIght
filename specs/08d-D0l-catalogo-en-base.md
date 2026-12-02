# D0l · El catálogo de informes en la base

- **Archivos:**
  - `backend/src/oversaight/base/migraciones/0008_catalogo.sql` (tablas `catalogo` y `cnv_salteada`) y la
    migración que rearma `informe` con la clave foránea a `catalogo` (decisión 12 y Pregunta 2);
  - `backend/src/oversaight/base/__init__.py` (`migrar`: el rearmado de `informe` con las claves foráneas apagadas
    fuera de la transacción, y el error claro sin base o sin migrar; decisiones 12 y 15);
  - `backend/src/oversaight/base/escribir.py` (alta de filas del catálogo y de salteadas; el CUIT de `informe` sale
    de la tabla) y `base/leer.py` (el catálogo, la fila de un `doc_id`, las particiones y las fuentes vistas);
  - `backend/src/oversaight/base/respaldo.py` (importar y exportar los dos CSV);
  - `backend/src/oversaight/rutas.py` (salen `catalogo`, `_fila`, `cuit`, `particion` y `particiones`, que leen el
    CSV);
  - `backend/src/oversaight/descarga.py` (`Catalogo` lee y escribe las tablas, y al final regenera los CSV);
  - `backend/src/oversaight/cli.py` (`descargar`, `ingestar`, `extraer` con `--all` sin holdout y `--holdout`,
    `monitorear`, `cargar --catalogo` y `exportar --catalogo`);
  - `backend/src/oversaight/revision/particion.py` y `evaluacion/dataset.py`; si 12b-D0m se cierra antes, también
    `monitoreo/evaluacion/casos.py` (decisión 18);
  - `deploy/desplegar.sh` (carga del catálogo antes de migrar y reextraer; decisión 14),
    `deploy/rutas-extraccion.txt` (`base/leer.py`; decisión 16) y `backend/tests/test_rutas_despliegue.py`;
  - las fixtures de los tests que hoy escriben `data/corpus/manifest.csv` (`gt_falso.py`, `monitoreo_falso.py`,
    `test_cargar.py`, `test_ingestar.py`, `test_descargar.py`, `test_hitl_flujo.py`, `test_ui_smoke.py`), tests
    unitarios y de funcionamiento;
  - `backend/src/oversaight/base/README.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `AGENTS.md`,
    `README.md`, `deploy/README.md`, `docs/particion.md` y `docs/abierto.md`.
- **Depende de:** D0f (descarga y catálogo), D0g (partición), D07a (base SQLite), D06 (revisión), D0e
  (evaluación), D0j (migración 7), D0k (deploy que reextrae).
- **Va después de:** 08c2-D05b. Escrita el 2026-11-29 como 03n; reordenada el 2026-12-01 antes de D07, porque las
  dos rearman la tabla `informe`.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01b (2026-11-30):* `0008_propuesta_llm.sql` ya usa el número 8 (`PRAGMA user_version = 8`): las migraciones de esta spec pasan a 0009 y siguientes.

## Objetivo

Que el catálogo del sistema (los informes descargados, con su PDF, hash, emisor, calificadora, fecha, fuentes y
partición) y las presentaciones salteadas de la CNV sean tablas de la base SQLite, y que todo el sistema los lea
de ahí: `descargar`, `ingestar`, `extraer`, `monitorear`, `evaluar`, la revisión y la interfaz web. La base
manda. `data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv` quedan como respaldo: se regeneran desde la
base y, si la base se pierde, se restauran a una base vacía. La base que manda es la del servidor (decisión 13):
una base local es una copia.

Resultado esperado a primera vista: sobre una base sin catálogo, `oversaight cargar --catalogo` deja 2672 filas en
`catalogo` y las salteadas en `cnv_salteada`. Después, `extraer --doc <doc_id>` toma el PDF y el CUIT de la tabla,
la interfaz oculta el holdout leyendo `catalogo.split`, `extraer --all` no extrae ningún informe del holdout
(`ingestar --all` sí los convierte; se extraen con `extraer --holdout`), y `exportar --catalogo` regenera los dos
CSV.

## Revisión previa

Decisiones de la persona (2026-11-29, antes de escribir la spec):
1. **Solo el catálogo del sistema.** `data/experimentos/corpus/manifest.csv` no cambia: es de los experimentos
   congelados.
2. **Sin controles extra sobre la partición.** `split` es una columna con `CHECK` del vocabulario
   (`dev`, `test`, `holdout`), sin triggers de solo alta ni tabla de historia.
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
11. **`extraer --all` nunca recorre el holdout,** para que no haya fuga: toma solo los `doc_id` con `split` `dev`
    o `test`, leídos de la tabla. El holdout se extrae solo con `extraer --holdout`, que toma todos los `doc_id`
    con `split = holdout` y nada más, para la medición final que pida la persona. `--doc`, `--all` y `--holdout`
    se excluyen entre sí, y `extraer --doc` con un `doc_id` del holdout falla con un mensaje que nombra
    `--holdout`. `ingestar --all` sí
    convierte el holdout, como hoy: la conversión no lee ni mide datos, y deja los artefactos listos para esa
    medición.

Decisiones de la revisión del PR #27 (2026-11-30; ya decididas, se implementan así):

12. **La migración no pierde datos ni falla sobre una base con informes.** El precedente de la 0006 no sirve:
    `decision` no tenía hijas, e `informe` tiene cinco con `ON DELETE CASCADE` (`hecho`, `nota`, `factor`,
    `pendiente` y `fragmento`, con sus triggers FTS) y siete vistas que dependen de ella (`v_historial_notas`,
    `v_informe_estado`, `v_informe_vigente`, `v_hecho_vigente`, `v_nota_vigente`, `v_factor_vigente` y
    `v_pendiente_estado`). Cada conexión prende `PRAGMA foreign_keys = ON`, y `migrar` corre cada script dentro de
    `BEGIN IMMEDIATE`, donde ese PRAGMA no tiene efecto. Así, el `INSERT … SELECT` a la tabla nueva falla con
    `catalogo` vacía y, si se llegara al `DROP TABLE informe`, borraría en cascada todo lo extraído. Lo que tiene
    que cumplir el rearmado:
    - las claves foráneas se apagan antes del `BEGIN` (un caso de `migrar` para esa migración) y se corre
      `PRAGMA foreign_key_check` antes del `COMMIT`: si hay filas huérfanas, rollback y error;
    - las siete vistas y el índice `informe_emisor_fecha` se borran y se recrean, cada una en su última versión
      (*aviso de D05b, 2026-12-02:* `v_hecho_vigente` y `v_pendiente_estado` son las de `0014_reauditoria.sql`, y
      `v_ultima_decision` también está ahí);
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
    no migran (con una base v7: «no such table: catalogo»). Desde esta spec esos cuatro comandos abren la base: sin
    archivo o con una versión menor, el mensaje nombra `cargar --catalogo` o la migración que falta.
16. **`base/leer.py` va a `deploy/rutas-extraccion.txt`:** decide qué `doc_id` toma `extraer` y el CUIT que se
    escribe en `informe`. Se revisan las raíces de `test_rutas_despliegue.py` y el motivo de la excepción `rutas`
    («dónde están las carpetas y el catálogo»), que deja de ser cierto.
17. **03l está cerrada:** la migración 7 está en `main` y la de esta spec es la 8 (y la 9, si se parte).
18. **Orden con 12b-D0m.** Si 12b-D0m se cierra antes, `monitoreo/evaluacion/casos.py` lee el catálogo del CSV y esta spec
    lo pasa a la tabla, como a `evaluacion/dataset.py`.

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

Pregunta para el plan (la decide la persona; al lado, la propuesta):
1. **Nombres.** Propuesta: en castellano, como el resto de la base: `doc_id`, `archivo`, `sha256`,
   `razon_social`, `cuit`, `calificadora`, `fecha`, `split` y `fuentes` (JSON con la lista de URL; hoy van
   separadas por espacio). El CSV de respaldo conserva los encabezados actuales, para que `cargar --catalogo` lea
   el CSV de hoy.
2. **Cómo se impone la clave foránea con el catálogo cargado** (decisión 12). Propuesta: dos migraciones. La 0008
   crea `catalogo` y `cnv_salteada`. La 0009 rearma `informe` con la clave, y `migrar` la aplica solo si `catalogo`
   tiene filas; si está vacía, se detiene en la 8 con el error que nombra `cargar --catalogo`. Con la decisión 14,
   en el servidor la 0009 se aplica en el mismo deploy.

Incongruencias a revisar:
1. `README.md` de la base dice que la base es derivada y se rearma desde `runs/`. `catalogo` y `cnv_salteada` no
   salen de `runs/`: son la fuente, y se restauran desde los CSV de respaldo. Hay que decirlo así, como se dijo de
   `monitoreo` y de `decision`.
2. `test_repo_rules.py` lee `data/corpus/manifest.csv` para comprobar que ningún `doc_id` concreto quede en el
   código. Es un control del repo, no del sistema: sigue sobre el CSV de respaldo.
3. `descarga.Catalogo` calcula la partición de un informe nuevo con las filas que ya tiene (por emisor antes de
   `HOLDOUT_DESDE`, `holdout` desde ahí). La regla no cambia; solo cambia de dónde lee las filas.
4. Hoy `evaluar` corre sin base. Desde esta spec necesita la base con el catálogo cargado.
5. `docs/abierto.md` (servidor, informes nuevos) dice que `ingestar`/`extraer --all` recorren el catálogo entero,
   holdout incluido. La decisión 11 resuelve la parte de `extraer`; el modo de operación de los informes nuevos (qué ve el
   equipo de lo que baja `descargar`, que desde el 2026-05-01 es todo holdout) sigue abierto. La entrada de la
   memoria se edita al cerrar.
6. `deploy/README.md` y `deploy/desplegar.sh` (`reextraer`) corren `ingestar --all` y `extraer --all --force` en
   el servidor: desde esta spec el segundo no extrae el holdout, y hay que decirlo en `deploy/README.md`.
7. Las correcciones de datos del catálogo anotadas en `docs/abierto.md` («Catálogo: …») siguen abiertas. Con esta
   spec se harían en la base, no en el CSV, pero no se hacen acá.
8. **Revisar antes del plan: la capa de `descarga`.** `ARCHITECTURE.md` la pone en la capa 2 y los `base.*` están
   en la 5: si `descarga.Catalogo` lee y escribe las tablas (Cambios 6), `test_capas_arquitectura` falla. La tabla
   de excepciones del sistema está vacía y «una excepción nueva se discute en su spec». Propuesta: subir `descarga`
   a una capa por encima de `base` (solo la importa `cli`), o que `cli` le pase lo leído y escriba lo nuevo. Se
   decide en la revisión previa del plan.

## Cambios

1. **Migración `0008_catalogo.sql`** (`PRAGMA user_version = 8`, tablas `STRICT`):
   - `catalogo`, una fila por informe descargado: `doc_id` TEXT PK, `archivo` TEXT NOT NULL UNIQUE, `sha256` TEXT
     NOT NULL UNIQUE, `razon_social`, `cuit`, `calificadora`, `fecha` TEXT, `split` TEXT NOT NULL CHECK (`dev`,
     `test`, `holdout`) y `fuentes` TEXT NOT NULL DEFAULT `'[]'` CHECK (`json_valid`) (decisión 10).
     Índice `catalogo_emisor_fecha (cuit, fecha)`.
   - `cnv_salteada`: `url` TEXT PK, `motivo` TEXT NOT NULL, `fecha` TEXT NOT NULL.
   - `informe.doc_id` → `catalogo (doc_id)` (decisión 5). SQLite no agrega claves foráneas a una tabla existente:
     se rearma `informe` con los requisitos de la decisión 12 y en el orden de la Pregunta 2. No como la 0006 con
     `decision`, que no tenía hijas.
2. **Escritura:** en `base/escribir.py`, el alta de un informe del catálogo, la suma de una URL a sus `fuentes` y
   el alta de una salteada.
3. **Lectura:** en `base/leer.py`, por la conexión de solo lectura: el PDF de cada `doc_id` (reemplaza
   `rutas.catalogo`), la fila de un `doc_id`, su CUIT y su `split`, el `split` de todos y las URL ya vistas
   (fuentes y salteadas). Con `catalogo` vacía, error con el mensaje de la decisión 8. Salen de `rutas.py` las
   funciones que leen el CSV.
4. **Respaldo** (`base/respaldo.py`):
   - exportar: reescribe `data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv` desde las tablas, cada uno
     con temporal y reemplazo (un corte no lo deja a medias);
   - importar: lee los dos CSV y los escribe en una transacción, solo si `catalogo` está vacía (decisión 4). Un
     `doc_id`, un `archivo` o un `sha256` repetido, o un `split` fuera del vocabulario, hacen fallar todo sin
     escribir nada.
5. **CLI:** `cargar --catalogo` importa y `exportar --catalogo` exporta. Los dos escriben su resumen en
   `eventos.jsonl` y en la consola.
6. **`descargar`:** `descarga.Catalogo` lee las tablas y escribe cada informe nuevo, cada URL vista y cada
   salteada en la base. Al terminar, exporta los dos CSV.
7. **Lectores:** `ingestar`, `extraer`, `monitorear`, `escribir.informe` (CUIT del emisor), `revision.particion` y
   `evaluacion.dataset` leen la tabla (decisión 7). `extraer --all` toma solo `dev` y `test` (decisión 11), y su
   ayuda lo dice; `extraer --holdout` toma solo el holdout, y `extraer --doc` rechaza un `doc_id` del holdout.
   `ingestar --all` sigue tomando todo el catálogo. `ingestar`, `descargar`, `evaluar` y `monitorear` abren la base,
   con el error de la decisión 15 si falta o no está migrada.
8. **Deploy** (decisión 14): `desplegar.sh` corre `cargar --catalogo` si `catalogo` está vacía, antes de
   `extraer --all --force` y antes de que la web migre. `base/leer.py` entra en `deploy/rutas-extraccion.txt`
   (decisión 16).
9. **Tests:** las fixtures que escriben el CSV pasan a sembrar la tabla con la escritura del punto 2.
10. **Documentación:** README de la base (tablas, diagrama, que `catalogo` y `cnv_salteada` son la fuente y se
   restauran desde los CSV), `ARCHITECTURE.md` (`base.escribir`, `base.leer`, `base.respaldo`, `rutas`, `descarga`,
   `cli`), `SPECS.md` (descarga, evaluación, revisión y holdout), la fila de catálogo de `DISTANCIA.md`,
   `AGENTS.md` (la fila de `data/corpus/manifest.csv` y los comandos, reemplazando texto), `README.md`,
   `deploy/README.md` (que la base del servidor manda, cómo la carga el deploy y que `extraer --all` no extrae el
   holdout),
   `docs/particion.md` (el `split` vive en la base) y `docs/abierto.md`.

## Criterios de aceptación

1. La migración 8 crea `catalogo` y `cnv_salteada` con sus claves, `UNIQUE`, `CHECK` e índice, y un `informe` con
   un `doc_id` que no está en `catalogo` falla.
2. `cargar --catalogo` sobre CSV de fixture y una base vacía deja una fila por línea de cada CSV, con sus
   columnas. Correrlo otra vez falla sin escribir nada.
3. Un CSV con un `doc_id`, un `archivo` o un `sha256` repetido, o con un `split` fuera del vocabulario, falla y no
   deja filas.
4. `exportar --catalogo` regenera los dos CSV desde la base, y `cargar --catalogo` de esos CSV en otra base vacía
   deja las mismas filas.
5. `descargar` (con la CNV falsa de D0f) escribe el informe nuevo en la tabla con la misma partición que hoy: la
   del emisor antes de `HOLDOUT_DESDE` y `holdout` desde ahí. Una presentación ya vista suma su URL a `fuentes` sin
   fila nueva, y una salteada queda en `cnv_salteada`. Al terminar, los CSV coinciden con la base.
6. `ingestar`, `extraer`, `monitorear`, la revisión y `evaluar` funcionan con los CSV borrados y la tabla
   sembrada, y rechazan un `doc_id` que no está en la tabla.
7. Con `catalogo` vacía, sin el archivo de la base o con una base en una versión menor, esos comandos (también
   `ingestar`, `descargar` y `evaluar`) y la interfaz fallan, y el mensaje nombra `cargar --catalogo` o la migración
   que falta, sin un error crudo de SQLite.
8. La revisión y la interfaz ocultan los `doc_id` con `split = holdout` de la tabla.
9. `extraer --force` de un informe no borra su fila de `catalogo`.
10. Con un catálogo con informes `dev`, `test` y `holdout`, `extraer --all` extrae solo los `dev` y `test`:
    ningún informe del holdout queda en `runs/` ni en la base. `extraer --holdout` extrae solo los del holdout,
    `extraer --doc` con un `doc_id` del holdout falla y nombra `--holdout`, e `ingestar --all` convierte los tres
    grupos.
11. Funcionamiento: sobre una base vacía, `cargar --catalogo` de CSV de fixture, `ingestar` y `extraer` de un
    informe de prueba y la lectura de la revisión, sin que ningún paso abra los CSV después de la carga.
12. Migrar una base v7 con informes, hechos, notas, factores, pendientes, fragmentos, decisiones y monitoreo (y el
    catálogo cargado) conserva todas las filas, y las siete vistas devuelven lo mismo que antes. Sin catálogo, la
    migración no rearma `informe`, no borra nada y el error nombra `cargar --catalogo`.
13. `desplegar.sh`, sobre una base v7 sin catálogo y CSV de fixture, carga el catálogo, migra y reextrae: el
    registro queda en `ok`. `deploy/rutas-extraccion.txt` incluye `base/leer.py`, y `test_rutas_despliegue.py`
    pasa.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```

Comandos de la persona (escriben la base local, que es una copia; `descargar` usa la red y corre sobre una base
descartable, decisión 13):

```powershell
uv run oversaight cargar --catalogo
uv run oversaight exportar --catalogo
uv run oversaight extraer --doc 30712156909-REFI-ML-20250717
uv run --no-sync streamlit run frontend/app.py
$env:OVERSAIGHT_BASE = "$env:TEMP\oversaight-prueba.sqlite"; uv run oversaight cargar --catalogo; uv run oversaight descargar
```

Salida esperada: la carga informa 2672 informes y las salteadas; una segunda carga falla porque la tabla ya tiene
filas. La exportación deja los mismos informes, sin `lote`, `paginas`, `capa_texto` ni `report_type`. `extraer` y
la interfaz funcionan como antes. `descargar` suma lo nuevo a la base descartable y regenera los CSV.

En el servidor (la persona): el primer deploy después del merge deja `runs/despliegue.json` con la reextracción en
`ok` y la web arriba con el catálogo cargado (decisión 14).

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ningún módulo del sistema
abra los CSV salvo `base.respaldo`, en que el holdout siga excluido en todas las lecturas de la revisión y en que
ningún camino de `extraer`, salvo `--holdout`, llegue a un informe del holdout, y en que la migración y el deploy no
pierdan filas ni dejen la web caída sobre una copia de la base real (decisiones 12 y 14).

## Fuera de alcance

- `data/experimentos/corpus/manifest.csv` y todo el paquete de experimentos.
- Sacar los CSV de respaldo: quedan como recuperación de la base del servidor y como entrada del primer deploy.
- Llevar a la base del servidor lo que se escribe en una copia local (ejecuciones del monitoreo, catálogo): ver
  `docs/abierto.md`.
- Controles sobre cambios de partición (triggers, historia).
- El modo de operación de los informes nuevos, que son holdout (`docs/abierto.md`).
- Medir el holdout: `evaluar --split` sigue con `dev`, `test` y `all`, y el holdout todavía no tiene ground
  truth (`docs/particion.md`).
- Borrar lo ya extraído del holdout: lo que `extraer --all` haya dejado en `runs/` o la base.
- Las correcciones de datos del catálogo anotadas en `docs/abierto.md`.
