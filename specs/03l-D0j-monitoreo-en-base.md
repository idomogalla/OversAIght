# D0j · Las ejecuciones del monitoreo en la base

- **Archivos:**
  - `backend/src/oversaight/base/migraciones/0007_monitoreo.sql` (tablas `monitoreo` y `monitoreo_causa`, vistas
    `v_ultimo_monitoreo` y `v_alerta`, triggers de solo alta e índice por emisor);
  - `backend/src/oversaight/base/escribir.py` (escribir una ejecución desde su JSON) y `base/leer.py` (alertas y
    causas);
  - `backend/src/oversaight/monitoreo/salida.py` (`ejecutado_en`, `mlflow_run_id` y `cuit` en el JSON),
    `monitoreo/trazas.py` (el id del run de MLflow) y `monitoreo/recorrido.py`;
  - `backend/src/oversaight/cli.py` (`monitorear` escribe en la base; `cargar --run` acepta una corrida de
    monitoreo);
  - `backend/src/oversaight/revision/consultas.py` (`listar_alertas` lee `v_alerta`), `revision/modelos.py` si
    hace falta, `frontend/paginas/alertas.py` y `frontend/componentes/estado.py`;
  - tests unitarios y de funcionamiento;
  - `backend/src/oversaight/base/README.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `docs/memoria.md`.
- **Depende de:** D0h y D0i (monitoreo y su JSON), D07a (base SQLite), D06 (`revision` y `frontend/`).
- **Va después de:** 03k. Registrada por la persona el 2026-11-29, fuera de orden: puede empezar con 03f y 04
  pendientes y no las bloquea. Adelanta la parte de persistencia de D12 («Persistir las alertas»).
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que cada ejecución de `oversaight monitorear` quede en la base SQLite del sistema, con o sin alerta, para medir el
monitoreo y mostrarlo en la web. El JSON de `runs/<run_id>/alertas/` sigue siendo la salida completa. La base
guarda lo que sirve para evaluar (motivo, notches, causas aceptadas y descartadas, rondas, origen del resumen,
costo, tokens y tiempos) y para mostrar (emisor, calificadora, fechas, nota anterior y nueva, resumen y causas con
página y cita). `cargar --run` rearma esas filas desde los JSON de una corrida de monitoreo, sin volver a llamar
al LLM.

Resultado esperado a primera vista: después de `monitorear --doc 30712156909-REFI-ML-20250717`, la página
«Alertas y monitoreo» muestra la baja A-.ar → BB.ar (5 notches) y, al elegirla, el resumen y las tres causas con
su página y cita. Un informe sin cambio deja su fila con `alerta = 0` y `motivo = 'sin_cambio'`, y no aparece en
la página.

## Revisión previa

Decisiones de la persona (2026-11-29, antes de escribir la spec):
1. **Quién escribe:** `monitorear` escribe la ejecución en la base al terminar, además del JSON. `cargar --run`
   también la rearma desde los JSON de una corrida de monitoreo.
2. **Qué se guarda:** todas las ejecuciones, con o sin alerta, con su `motivo` (si hubo alerta lo calculan las
   vistas, decisión 16).
3. **Reproceso:** las ejecuciones sobreviven a `extraer --force`. Como `decision`, se ligan al informe por
   `doc_id`, sin clave foránea, y son de solo alta: triggers rechazan `UPDATE` y `DELETE` en las dos tablas.
   Guardan una foto de las notas comparadas, porque la nota del informe puede cambiar al reprocesarlo.
4. **Repetición:** cada ejecución es una fila nueva. `v_ultimo_monitoreo` da la última por `doc_id`, por
   `ejecutado_en` y después por `id`.
5. **Tablas:** dos, con lo que sirve para evaluar y mostrar (ver «Cambios», 1). Las notas comparadas van en un
   JSON, `monitoreo.comparaciones`, con un elemento por `tipo` + `tipo_instrumento` + `alcance_moneda`: si bajan
   las dos notas de emisor (local y extranjera), quedan las dos. Las causas son de la ejecución, no de cada nota,
   porque suelen ser las mismas y son difíciles de separar. La configuración entera (temperatura, seed, endpoint,
   proveedor), los tokens de caché, las notas de cada previo, el resumen descartado
   y las cifras sin fuente quedan solo en el JSON.
6. **Nombre:** la tabla es `monitoreo`, porque guarda también lo que no alertó. La vista `v_alerta` da las
   ejecuciones vigentes con `alerta = 1`, y `listar_alertas` la lee en lugar de la tabla `alerta`, que no existe.
   D12 decide después su propia tabla para los demás tipos.
7. **Web:** una tabla de alertas (emisor, calificadora, fecha, nota anterior → nueva, notches) con los filtros de
   emisor y calificadora que ya existen. Al elegir una alerta, se ven el resumen y las causas aceptadas con página
   y cita. Sin severidad: el filtro de severidad queda solo para los «eventos observables».
8. **MLflow:** el JSON suma `mlflow_run_id`, y la columna lo copia.
9. **Corridas viejas:** la persona corre `cargar --run` sobre las tres corridas de monitoreo de `runs/`. Las dos
   del 2026-11-28 (METALFOR) tienen el formato anterior a D0i (`comparaciones`, `resumen_origen` y `detalle`
   arriba). `cargar` lee solo el formato actual, así que fallan y quedan afuera, y se anota. La del 2026-11-29
   (REFI, `20261129-144911-monitoreo-82299b`) sí entra.
10. **Recarga:** `UNIQUE (run_id, doc_id)`. Si la ejecución ya está, `cargar` la saltea y la cuenta como
    salteada. La misma corrida nunca queda dos veces.
11. **Falla al escribir:** `monitorear` escribe primero el JSON y después la base, en una transacción. Si la base
    falla (por ejemplo, porque está bloqueada), `ROLLBACK`, sin filas a medias. El comando sale con código 1 y
    avisa que se recupera con `cargar --run <run_id>`, sin volver a pagar el LLM.
12. **Campos nuevos del JSON:** `ejecutado_en` (ISO, segundos), `mlflow_run_id` y `cuit` (en `nuevo`). En la
    corrida de REFI del 2026-11-29 no están, así que entra con esas tres columnas en `NULL`. Solo pueden faltar
    en corridas anteriores a esta spec.
13. **Fuera de alcance:** la revisión humana de alertas.
14. **Notas de dos alcances:** no hay una nota «principal»: `comparaciones` trae una por alcance comparado, y cada
    una se identifica por `tipo` + `tipo_instrumento` + `alcance_moneda`. No hay columnas de nota ni
    `notches_max` en `monitoreo`: las vistas las calculan.
15. **Preparado para D12:** cada elemento de `comparaciones` lleva `tipo`, que hoy vale solo `nota`. D12 suma
    tipos (`perspectiva`, `rating_watch`, `retiro`, `ratio`) como elementos nuevos, cada uno con su `anterior` y su
    `nueva`.
16. **Derivados en la vista, no en la tabla (3FN):** `alerta` no es columna. Las vistas la calculan: hay alerta
    si algún elemento de `comparaciones` bajó (`notches > 0`). Cuando D12 sume tipos, cambia la vista, no la tabla.
17. **Vocabularios con `CHECK`**, como el resto de la base. Un valor nuevo pide una migración que rearma la tabla,
    como hizo la 0006 con `decision`.
18. **Ronda de cada descarte:** `monitoreo_causa` guarda `ronda` y `posicion`, que salen del id «ronda-posición»
    del JSON. En una causa aceptada quedan `NULL`, porque el JSON no dice en qué ronda pasó.
19. **Índice por emisor:** `(cuit, calificadora, fecha_publicacion)` en `monitoreo`, para los filtros de la web,
    la ficha del emisor y D09.
20. **Revisión humana futura, por clave natural:** una decisión sobre una ejecución la va a nombrar por
    `(run_id, doc_id)`, y sobre una causa, también por `orden`. Así sobrevive a borrar la base y rearmarla con
    `cargar`, donde cambian los `id`. Esta spec solo lo deja escrito en el README de la base.
21. **Holdout:** `cargar --run` no rechaza un `doc_id` del holdout ni del benchmark. `listar_alertas` sigue
    filtrando el holdout al leer.
22. **Lista de la web:** una fila por informe con alerta, con todas las notas que bajaron («local A-.ar → BB.ar
    (5) · extranjera B.ar → CCC.ar (2)») y sus causas debajo. Contar alertas es contar informes.
23. **Sin `config_hash`:** la configuración queda solo en el JSON.

Armonía con el resto de la base (revisión del 2026-11-29 contra las migraciones 1 a 6):
24. **Duraciones en milisegundos enteros:** `duracion_ms` y `duracion_llm_ms`, `INTEGER CHECK (>= 0)`, porque
    la base no usa `REAL`. El JSON sigue en segundos.
25. **Forma de cada comparación:** la de `deteccion._comparar`, con los nombres de columna de la tabla `nota`:
    `{"tipo": "nota", "tipo_instrumento": "issuer_long_term", "alcance_moneda": "local", "instrumento": …,
    "anterior": {"nota": "A-.ar", "perspectiva": "estable"}, "nueva": {"nota": "BB.ar", "perspectiva": null},
    "notches": 5}`. Así ningún nombre choca con `nota.nota_anterior`, que es la nota anterior que menciona el
    informe.
26. **Nombres:** la vista de la última ejecución es `v_ultimo_monitoreo`, como `v_ultima_decision`, porque en la
    base «vigente» quiere decir aprobado o resuelto por una persona. La tabla de causas es `monitoreo_causa`.
27. **Convenciones de la base:** índices `monitoreo_informe` y `monitoreo_emisor_fecha` (`<tabla>_<qué>`, como
    `informe_emisor_fecha`); triggers `monitoreo_sin_update`, `monitoreo_sin_delete`, `monitoreo_causa_sin_update`
    y `monitoreo_causa_sin_delete`, cada uno con su mensaje («monitoreo es solo de alta: …»); `monitoreo_causa`
    con `ON DELETE CASCADE`, como todo hijo de la base (los triggers igual impiden el borrado); `comparaciones
    NOT NULL DEFAULT '[]'`, como `senales`.

Incongruencias a revisar:
1. `README.md` de la base dice que la base es derivada y que solo `decision` no se reconstruye. `monitoreo`
   tampoco depende de `informe`, pero se rearma con `cargar --run` desde `runs/`: hay que decirlo así.
2. `nota.nota_anterior` ya existe y es la nota anterior **que menciona el informe**. Resuelto con la decisión 25:
   en `comparaciones`, la nota del informe anterior va en `anterior.nota`.
3. La regla de la alerta queda repetida: en Python, `monitoreo.deteccion._motivo` decide `motivo` (`downgrade` si
   algún alcance tiene `notches > 0`), y en SQL, la vista calcula `alerta` con la misma condición sobre
   `comparaciones`. Hoy coinciden, porque las dos salen de los mismos notches. Un test (criterio 2) las mantiene
   iguales si una cambia y la otra no.

## Cambios

1. **Migración `0007_monitoreo.sql`** (`PRAGMA user_version = 7`, tablas `STRICT`):

   `monitoreo`, una fila por ejecución:

   | Columna | Tipo | Sale del JSON |
   |---|---|---|
   | `id` | INTEGER PK | |
   | `run_id` | TEXT NOT NULL | la carpeta de la corrida |
   | `ejecutado_en` | TEXT | `ejecutado_en` (`NULL` solo en corridas viejas) |
   | `mlflow_run_id` | TEXT | `mlflow_run_id` (ídem) |
   | `doc_id` | TEXT NOT NULL | `doc_id` |
   | `cuit` | TEXT | `nuevo.cuit` (ídem) |
   | `calificadora`, `fecha_publicacion` | TEXT | `nuevo` |
   | `doc_id_anterior`, `fecha_anterior` | TEXT | `previos[0]`; `NULL` sin previos |
   | `motivo` | TEXT NOT NULL CHECK | `motivo`: `downgrade`, `upgrade`, `sin_cambio`, `nota_fuera_de_escala`, `sin_fecha`, `sin_cuit`, `sin_calificadora`, `sin_anterior`, `nota_nueva_sin_aprobar`, `sin_nota_de_emisor`, `anterior_sin_nota_aprobada` |
   | `comparaciones` | TEXT NOT NULL DEFAULT `'[]'` CHECK (`json_valid`) | un elemento por alcance de `nuevo.notas` que también está en `previos[0].notas` (los que comparó la detección), con la forma de la decisión 25 (`notches` es `null` fuera de escala); `[]` si no hubo comparación |
   | `resumen`, `resumen_origen` | TEXT, TEXT CHECK (`llm`, `plantilla`) | `resumen.texto`, `resumen.origen`; `NULL` sin alerta |
   | `causas_propuestas`, `rondas_de_control` | INTEGER | ídem |
   | `modelo` | TEXT NOT NULL | `modelo.modelo` |
   | `version_prompt`, `versiones_skills` | TEXT, TEXT (JSON, `json_valid`) | `versiones` |
   | `llamadas`, `tokens_entrada`, `tokens_salida` | INTEGER | `uso` |
   | `costo_usd` | TEXT | `uso.costo_usd` (el `Decimal` canónico, nunca `REAL`) |
   | `duracion_ms`, `duracion_llm_ms` | INTEGER CHECK (`>= 0`) | `duracion_s` y `uso.duracion_llm_s`, en milisegundos redondeados |

   `UNIQUE (run_id, doc_id)` e índices `monitoreo_informe (doc_id, ejecutado_en, id)` y
   `monitoreo_emisor_fecha (cuit, calificadora, fecha_publicacion)`.
   `cuit`, `calificadora` y las fechas repiten datos de `informe` a propósito: son la foto de lo que vio la
   detección (decisión 3).

   `monitoreo_causa`, una fila por causa aceptada o descartada: `id` PK, `monitoreo_id` NOT NULL →
   `monitoreo (id)` `ON DELETE CASCADE` (decisión 27), `orden` (posición en su lista del JSON),
   `aceptada` (0/1), `enunciado`, `doc_id`, `pagina`, `cita`, `error`, `ronda` y `posicion` (decisión 18).
   `CHECK`: `aceptada = 1` si y solo si `error`, `ronda` y `posicion` son `NULL`.
   `UNIQUE (monitoreo_id, aceptada, orden)`, que también sirve de índice para leer las causas de una ejecución.

   Triggers que rechazan `UPDATE` y `DELETE` en las dos tablas, con los nombres y mensajes de la decisión 27.

   `v_ultimo_monitoreo`: la última ejecución de cada `doc_id`, con `alerta` (0/1) y `notches_max` calculados de
   `comparaciones` con `json_each`. `v_alerta`: las de `v_ultimo_monitoreo` con `alerta = 1`, una fila por
   informe (decisión 22).
2. **JSON:** `salida.armar` suma `ejecutado_en`, `mlflow_run_id` (de `trazas.run`) y `nuevo.cuit`. El resto del
   JSON no cambia.
3. **Escritura:** una función en `base/escribir.py` recibe `run_id` y el contenido del JSON y escribe la
   ejecución y sus causas en una transacción. Si `(run_id, doc_id)` ya está, no escribe nada y lo informa. La usan
   `monitorear` y `cargar`.
4. **`monitorear`:** después del JSON, abre la conexión de escritura (`base.escritura()`, `migrar`) y escribe la
   ejecución. Si falla, sale con código 1 y el mensaje de recuperación (decisión 11). La detección y el análisis
   siguen usando la conexión de solo lectura.
5. **`cargar --run`:** si la corrida tiene `alertas/*.json` en lugar de `predictions/`, carga cada ejecución con
   la función del punto 3: saltea las que ya están (decisión 10), registra en `eventos.jsonl` las que fallan y
   sale con código 1 si alguna falló. Su ayuda dice que acepta también una corrida de `monitorear`.
6. **Lecturas** (`base/leer.py`, conexión de solo lectura): las alertas vigentes con filtro opcional de CUIT y
   calificadora, cada una con sus comparaciones que bajaron, y las causas aceptadas de una ejecución, ordenadas por
   `orden`.
7. **Web:** `listar_alertas` lee las alertas con la lectura del punto 6 (sigue sin holdout) y `alertas.py` muestra
   la tabla y el detalle (decisión 7). Lo que hoy dice «Motor de alertas pendiente de conexión» desaparece.
8. **Documentación:** el README de la base (tablas, diagrama, vistas, que `monitoreo` sobrevive al reproceso,
   consulta de ejemplo de alertas, la forma de `comparaciones` y la clave natural para una revisión futura), `ARCHITECTURE.md` (`base.escribir`,
   `base.leer`, `monitoreo.salida` y `cli`), `SPECS.md` («Monitoreo (MVP)»), la fila de alertas de
   `DISTANCIA.md` (que dice «todavía fuera de la base») y `docs/memoria.md`.

## Criterios de aceptación

1. La migración 7 crea las dos tablas y las dos vistas. Un `UPDATE` o un `DELETE` en `monitoreo` o
   `monitoreo_causa` falla.
2. Un JSON de downgrade en dos alcances, escrito con la función del punto 3, deja una fila en `monitoreo`: los dos
   elementos en `comparaciones`, `alerta = 1` en la vista, resumen, uso y `costo_usd` como texto `Decimal`. Deja
   también una fila por causa aceptada y por descartada, con su página, cita y error, y en las descartadas, su
   ronda y posición. En cada JSON de prueba, `motivo` coincide con lo que la vista calcula de `comparaciones`.
3. Un JSON sin alerta (`sin_cambio` y `sin_anterior`) deja su fila con `alerta = 0`, sin causas, y no aparece en
   `v_alerta`.
4. Escribir dos veces el mismo `(run_id, doc_id)` deja una sola fila. Dos corridas del mismo `doc_id` dejan dos
   filas, y `v_ultimo_monitoreo` devuelve la más reciente.
5. Reescribir el informe con `escribir.informe` (como `extraer --force`) no borra sus ejecuciones.
6. El JSON de `monitorear` trae `ejecutado_en`, `mlflow_run_id` y `nuevo.cuit`.
7. Un JSON sin esos tres campos (formato del 2026-11-29) se carga con las tres columnas en `NULL`. Uno con el
   formato anterior a D0i falla y no deja filas.
8. Si la escritura en la base falla, no queda ninguna fila de esa ejecución, el JSON sí queda y `monitorear` sale
   con código 1 y el mensaje que nombra `cargar --run`.
9. `listar_alertas` devuelve las alertas de `v_alerta`, una por informe, con sus notas que bajaron, el filtro de
   emisor y calificadora y sin holdout, y las causas de una alerta en orden.
10. Funcionamiento: sobre la base de fixtures y con el LLM falso de D0h, `monitorear` de un downgrade y de un
    informe sin cambio deja dos filas, y `cargar --run` sobre esa corrida no agrega ninguna (las dos salteadas).

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```

Comandos de la persona (usan la base local y, el último, el LLM):

```powershell
uv run oversaight cargar --run 20261129-144911-monitoreo-82299b
uv run oversaight cargar --run 20261128-180603-monitoreo-75b033
uv run oversaight cargar --run 20261128-180631-monitoreo-23b5f8
uv run oversaight monitorear --doc 30712156909-REFI-ML-20250717
uv run --no-sync streamlit run frontend/app.py
```

Salida esperada: la primera carga 1 ejecución; las dos del 2026-11-28 fallan por formato (desvío anotado);
`monitorear` deja una segunda fila de REFI, que pasa a ser la vigente. En la página «Alertas y monitoreo» se ve
la baja con sus causas.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en el esquema: tipos, `CHECK`,
claves e índices, triggers de solo alta, `json_valid`, que ningún dato derivado quede guardado como columna
(decisión 16) y que ninguna columna repita lo que ya está en otra tabla sin ser la foto que pide la decisión 3.

## Fuera de alcance

- La revisión humana de alertas (confirmar o descartar una alerta o una causa).
- Los demás tipos de alerta de D12 (perspectiva, Rating Watch, retiro, ratios) y la severidad.
- Guardar en la base la configuración entera del agente, los tokens de caché, las notas de cada previo, el
  resumen descartado y las cifras sin fuente: quedan en el JSON.
- Leer el formato del JSON anterior a D0i.
