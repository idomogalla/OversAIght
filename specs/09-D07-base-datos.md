# D07 · Base de datos: métricas versionadas con identidad propia

- **Archivos:**
  - `backend/src/oversaight/base/`: una migración nueva, `escribir.py`, `leer.py`, `claves.py` y `README.md`;
  - `backend/src/oversaight/router.py`, `config/sistema/autonomia.yaml`, `backend/src/oversaight/cli.py` y
    `backend/src/oversaight/completado/` (cada etapa escribe su versión);
  - tests unitarios y de funcionamiento;
  - `AGENTS.md`, `ARCHITECTURE.md`, `SPECS.md` y `DISTANCIA.md`.
- **Depende de:** D07a (base SQLite), D0l (catálogo en la base), D0n (deploy sin reextracción y con respaldo),
  D01b (completado), D02 (confianza), D03 (router) y D05 (staging).
- **Va después de:** 08e-D0n. **Se mergea junto con 09b-D07e:** entre las dos, la revisión humana no funciona.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Hoy una métrica se identifica por su contenido (`doc_id` más la `clave`: indicador, período, meses, tipo y
moneda). Si el LLM completa el período, la clave cambia y la métrica pasa a ser otra. Además, reextraer borra el
informe y lo escribe de nuevo, y lo que leyeron las reglas, lo que completó el LLM y por qué el router la mandó a
revisión no quedan en la base.

Esta spec da a cada dato una **identidad propia** y guarda su **recorrido completo** (decisiones de la persona,
2026-12-02):
- **Tablas versionadas.** `metrica`, `calificacion` y `factor` guardan una fila por etapa. Cada dato tiene un UUID
  (`metrica_id`, `calificacion_id`, `factor_id`) que se asigna al insertarlo. La PK es `(<dato>_id, version)`:
  `version` arranca en 1 y suma uno por etapa, en la misma transacción. Cada fila copia el estado anterior y le
  agrega lo suyo. La vigente es la última, sin contar las de `reauditoria`.
- **Etapas:** `reglas`, `llm`, `ruteo`, `revision`, `reauditoria` y `calculo` (la calculadora recalcula un
  derivado).
- **Sin conversión de datos.** La base del servidor no tiene revisiones humanas ni propuestas del LLM (copia del
  2026-12-02: `decision` y `propuesta_llm` vacías): todo lo que tiene se regenera desde la ingesta. La migración
  crea el esquema nuevo vacío y la persona reextrae una vez a mano. Se niega a correr si `decision` o
  `propuesta_llm` tienen filas.
- **Ejecuciones:** la tabla `ejecucion` (PK `ejecucion_id`, el `run_id` de hoy) registra cada `descargar`,
  `extraer`, `completar` y `monitorear`, con comando, commit, `config_hash`, inicio y fin. Las filas de revisión
  humana van sin ejecución: las identifican `autor` y `creado_en`.
- **Sin `informe`, `pendiente` ni `decision`.** Emisor, calificadora y fecha salen de `catalogo`, que manda. Si lo
  impreso no coincide con el catálogo, todos los datos del informe van a revisión con motivo
  `informe_pendiente`. La bandeja es una vista. La decisión de la persona es la columna `decision` (`confirmar`,
  `corregir`, `no_esta`), que no choca con `accion`, la acción de la calificadora.
- **Sin vínculo entre ejecuciones.** Reextraer es manual y de testing: crea UUID nuevos, y sus revisiones se hacen
  de nuevo. Lo vigente de un informe es lo de su última ejecución de `extraer`. El deploy ya no reextrae (08e-D0n).
- **Duplicados por columnas.** Dos métricas de la misma ejecución con igual concepto, período, meses, tipo y
  moneda son la misma cifra leída dos veces: si el valor coincide se aprueba una; si no, las dos van a revisión.
- **Router corto, sin autonomía por grupo.** Lo que toca el LLM lo ve una persona. El código de grupos, autonomía
  y vigilancia queda en el repo, desactivado.

Resultado esperado a primera vista:
- `leer.historia(metrica_id)` muestra las etapas de una métrica, de las reglas a la vigente;
- una métrica a la que el LLM le completa el período conserva su UUID;
- desplegar un cambio de reglas no toca la base.

## Revisión previa

Qué consultar: `backend/src/oversaight/base/README.md`, `escribir.guardar`, las vistas `v_*_vigente`,
`router.decidir`, `vigilancia.py`, `completado/aplicar.py` y `deploy/README.md`.

Decisiones respondidas (2026-12-02):
1. **Identidad:** un UUID por dato al insertarlo, más `ejecucion_id`. Sin vínculo con ejecuciones anteriores.
2. **Una tabla por tipo de dato, versionada.** No hay tabla aparte de cambios ni de decisiones.
3. **El deploy no reextrae y respalda la base antes de migrar:** lo hace 08e-D0n, desplegada antes que esta.
4. **Autonomía desactivada:** `autonomia.yaml` lleva `activa: false`, el router no consulta grupos y la CLI no
   llama a la vigilancia. `vigilancia.py`, el gate y el comando `autonomia` quedan sin cambios, y sus tests se
   saltean con el motivo «autonomía desactivada (D07)». Para reactivarla hay que adaptarlos al esquema nuevo.
5. **Período incompleto:** si después de las reglas y del LLM falta el cierre, la métrica va a revisión
   (`duda_router`); una derivada no.
6. **Definiciones de notas del anexo de FIX:** pasan a `metodologia_glosario` (`config/sistema/secciones.yaml`).
7. **Proyecciones:** el contrato no cambia hasta que aparezcan.
8. **Embeddings:** pasaron a D09.
9. **Migración sin conversión** (2026-12-02): esquema nuevo vacío y reextracción manual, con el control de que no
   haya decisiones ni propuestas del LLM. Se conservan `catalogo`, `cnv_salteada`, `emisor`, `monitoreo` y
   `monitoreo_causa`.
10. **`null_confirmado` sin sorteo:** el router deja de mandar el 10 % al azar (`muestra_null`); lo que toca el
    LLM ya va a revisión.
11. **Lo que el PDF dice de sí mismo:** el nombre impreso va a `emisor.nombre` (como hoy) y la fecha impresa, a una
    columna de `catalogo` que escribe `extraer`, para compararla con la del catálogo. El tipo de informe se
    descarta: ninguna lectura lo usa.
12. **`completar` escribe sobre la extracción vigente** (la última ejecución de `extraer`): la identidad de cada
    dato sale de la base. Las reglas corren en memoria solo para saber dónde mirar (qué quedó `null` y en qué
    fragmento); no se guarda nada más. Si no leen lo que se guardó al extraer, pide reextraer (2026-12-02).

## Cambios

1. Migración: si `decision` o `propuesta_llm` tienen filas, aborta con un mensaje que lo explica. Si no, borra
   `informe`, `hecho`, `nota`, `factor`, `pendiente`, `decision`, `fragmento` y sus vistas; crea `ejecucion`, las
   tablas versionadas y `fragmento` (ligado a `catalogo`), vacías; y crea las vistas de lo vigente y de la bandeja.
2. `extraer` registra su ejecución y escribe la versión 1 (`reglas`) de cada dato con UUID nuevo, más los
   fragmentos. `completar` escribe la versión `llm` del dato que completa, o crea uno nuevo si las reglas no lo
   encontraron, con `propuesta_id`.
3. Confianza y router escriben la versión `ruteo` con señales, confianza, puntaje, `ruteo` (`aprobar`,
   `revisar` o `bloquear`) y `motivo`: al extraer (desvío al implementar: sin ella, la bandeja quedaría vacía
   hasta correr `completar`, que llama al LLM) y al completar, si los datos o la decisión cambiaron.
4. `router.decidir`: aprueba solo la lectura limpia de las reglas; todo dato del LLM va a revisión con motivo
   `llm`; se mantienen `informe_pendiente`, `bloqueado`, `duplicado`, `duda_router` y `llm_agotado`. Una métrica
   no derivada sin `period_end` va con `duda_router` (`sin_cierre`).
5. `leer`: lecturas por emisor y fecha de corte sobre las vistas nuevas, y `leer.historia(tipo, id)`.
6. Regla de `secciones.yaml` para las definiciones de notas (por su rótulo, «Categoría A(arg):»: las reglas de
   títulos no alcanzan, porque van dentro del dictamen), y aviso en las specs pendientes que nombran `informe`,
   `pendiente`, `decision`, grupos o autonomía.

## Criterios de aceptación

1. Desde una base en la última migración con datos extraídos, la migración nueva deja el esquema nuevo vacío y
   conserva el catálogo; con una fila en `decision` o en `propuesta_llm`, aborta sin cambiar nada.
2. Extraer y completar un informe deja por métrica las versiones `reglas`, `llm` (si el LLM intervino) y `ruteo`,
   con el mismo UUID aunque el LLM haya completado el período, y cada versión conserva lo de la anterior.
3. Insertar dos veces la misma versión de un dato falla por la PK, y la transacción no deja filas a medias.
4. Dos métricas de la misma ejecución con igual concepto, período, meses, tipo y moneda: con el mismo valor se
   aprueba una; con valores distintos, las dos van a revisión con motivo `duplicado`.
5. El router aprueba solo la lectura limpia de las reglas; un dato del LLM va a revisión con motivo `llm` aunque
   `autonomia.yaml` tenga grupos; una métrica sin `period_end` va con `duda_router`.
6. Reextraer un informe crea una ejecución nueva, y las lecturas devuelven solo sus datos.
7. Las lecturas por emisor y fecha de corte siguen parametrizadas, de solo lectura y sin datos posteriores al
   corte; `buscar` no devuelve las definiciones de notas salvo que se pida su categoría.
8. Funcionamiento: extraer la fixture, completarla con un LLM falso y leer la historia de una métrica.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona aplica el cambio al servidor en este orden:
1. **Antes:** comprueba que el servidor tenga desplegada 08e-D0n, la base en la versión anterior a esta migración
   y `decision` y `propuesta_llm` vacías.
2. **Ensayo:** baja la base con «Descargar base» de la web, la migra y la reextrae en local con la rama de D07 y
   D07e (`extraer` migra antes de escribir), y abre la web sobre ella:
   ```powershell
   $env:OVERSAIGHT_BASE = "<ruta de la copia>"
   uv run oversaight extraer --all
   ```
3. **Merge:** D07 y D07e en un solo PR, con `oversaight-tareas.timer` apagado. El deploy copia la base a
   `oversaight.sqlite.antes-v<N>`, migra y levanta la web nueva, con la base vacía.
4. **Reextracción:** la persona corre una vez en el servidor
   `docker compose run --rm tareas oversaight extraer --all` (tarda horas) y vuelve a encender el timer.
5. **Control:** la bandeja y las fichas se ven como en el ensayo.
6. **Si algo falla:** restaurar la copia `antes-v<N>` (`deploy/README.md`) y revertir el merge en `main`.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la migración, SQL
parametrizado y que ninguna lectura devuelva una versión que no es la vigente.

## Fuera de alcance

- La interfaz y el código de revisión humana, la calculadora y la re-auditoría (09b-D07e).
- Reactivar la autonomía por grupo, o cambiarla por otro criterio.
- Embeddings y búsqueda híbrida (D09).
- Las métricas de evolución del sistema (D13).
