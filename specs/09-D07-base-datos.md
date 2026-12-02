# D07 · Base de datos: métricas versionadas con identidad propia

- **Archivos:**
  - `backend/src/oversaight/base/`: una migración nueva, `escribir.py`, `leer.py`, `claves.py` y `README.md`;
  - `backend/src/oversaight/router.py`, `config/sistema/autonomia.yaml`, `backend/src/oversaight/cli.py` y
    `backend/src/oversaight/completado/` (cada etapa escribe su versión);
  - `deploy/desplegar.sh`, `deploy/README.md`, `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt`;
  - tests unitarios y de funcionamiento;
  - `AGENTS.md`, `ARCHITECTURE.md`, `SPECS.md` y `DISTANCIA.md`.
- **Depende de:** D07a (base SQLite), D0l (catálogo en la base), D01b (completado), D02 (confianza), D03 (router)
  y D05 (staging).
- **Va después de:** 08d-D0l. **Se mergea junto con 09b-D07e:** entre las dos, la revisión humana no funciona.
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
- **Etapas:** `reglas`, `llm`, `ruteo`, `revision`, `reauditoria`, `calculo` (la calculadora recalcula un
  derivado), y `migracion` para los datos que ya estaban en la base.
- **Ejecuciones:** la tabla `ejecucion` (PK `ejecucion_id`, el `run_id` de hoy) registra cada `descargar`,
  `extraer`, `completar` y `monitorear`, con comando, commit, `config_hash`, inicio y fin. Las filas de revisión
  humana van sin ejecución: las identifican `autor` y `creado_en`.
- **Sin `informe`, `pendiente` ni `decision`.** Emisor, calificadora y fecha salen de `catalogo`, que manda. Si lo
  impreso no coincide con el catálogo, todos los datos del informe van a revisión con motivo
  `informe_pendiente`. La bandeja es una vista. La decisión de la persona es la columna `decision` (`confirmar`,
  `corregir`, `no_esta`), que no choca con `accion`, la acción de la calificadora.
- **Sin vínculo entre ejecuciones.** Reextraer es manual y de testing: crea UUID nuevos, y sus revisiones se hacen
  de nuevo. Lo vigente de un informe es lo de su última ejecución de `extraer`. El deploy no reextrae.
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
`router.decidir`, `vigilancia.py`, `completado/aplicar.py` y `deploy/README.md` (§6).

Decisiones respondidas (2026-12-02):
1. **Identidad:** un UUID por dato al insertarlo, más `ejecucion_id`. Sin vínculo con ejecuciones anteriores.
2. **Una tabla por tipo de dato, versionada.** No hay tabla aparte de cambios ni de decisiones.
3. **El deploy no reextrae ni marca «falta ingestar».** Se borran las dos listas de `deploy/` y la regla de
   `AGENTS.md` que las nombra.
4. **Autonomía desactivada:** `autonomia.yaml` lleva `activa: false`, el router no consulta grupos y la CLI no
   llama a la vigilancia. `vigilancia.py`, el gate y el comando `autonomia` quedan sin cambios, y sus tests se
   saltean con el motivo «autonomía desactivada (D07)». Para reactivarla hay que adaptarlos al esquema nuevo.
5. **Período incompleto:** si después de las reglas y del LLM falta el cierre, la métrica va a revisión
   (`duda_router`); una derivada no.
6. **Definiciones de notas del anexo de FIX:** pasan a `metodologia_glosario` (`config/sistema/secciones.yaml`).
7. **Proyecciones:** el contrato no cambia hasta que aparezcan.
8. **Embeddings:** pasaron a D09.

Preguntas para la persona:
1. **`null_confirmado`.** Hoy el router manda a revisión el 10 % al azar (`muestra_null`). No es un dato, así que la
   autonomía no lo alcanza. ¿Se mantiene el sorteo?
2. **Datos del servidor.** La migración pasa cada fila de `hecho`, `nota`, `factor` y `pendiente` a una versión 1
   con etapa `migracion` y un UUID nuevo. Las decisiones se convierten en versiones `revision` (y `reauditoria`
   las de `ronda = 2`), en orden de `id`, y se ligan por `(doc_id, clave)`. Una decisión que no encuentra su dato
   se informa y no se migra. ¿De acuerdo?
3. **Lo que el PDF dice de sí mismo.** Sin `informe`, el nombre impreso pasa a `emisor.nombre` (como hoy) y el tipo
   de informe y la fecha impresa, a columnas de `catalogo` que escribe `extraer`. ¿De acuerdo, o el tipo no se usa
   y se descarta?

## Cambios

1. Migración: crea `ejecucion` y las tablas versionadas; pasa los datos y decisiones existentes (pregunta 2);
   borra `informe`, `pendiente`, `decision` y sus vistas; y crea las vistas de lo vigente y de la bandeja.
2. `extraer` registra su ejecución y escribe la versión 1 (`reglas`) de cada dato con UUID nuevo, más los
   fragmentos. `completar` escribe la versión `llm` del dato que completa, o crea uno nuevo si las reglas no lo
   encontraron, con `propuesta_id`.
3. Al terminar `completar` (también si no hubo nada que pedir), confianza y router escriben la versión `ruteo`
   con señales, confianza, puntaje, `ruteo` (`aprobar`, `revisar` o `bloquear`) y `motivo`.
4. `router.decidir`: aprueba solo la lectura limpia de las reglas; todo dato del LLM va a revisión con motivo
   `llm`; se mantienen `informe_pendiente`, `bloqueado`, `duplicado`, `duda_router` y `llm_agotado`. Una métrica
   no derivada sin `period_end` es `incompleto`.
5. `leer`: lecturas por emisor y fecha de corte sobre las vistas nuevas, y `leer.historia(tipo, id)`.
6. Deploy: `desplegar.sh` deja de reextraer y de marcar `falta_ingestar`; se borran las dos listas.
7. Regla de `secciones.yaml` para las definiciones de notas, y aviso en las specs pendientes que nombran
   `informe`, `pendiente`, `decision`, grupos o autonomía.

## Criterios de aceptación

1. Desde una base en la última migración, con datos y decisiones, la migración nueva lleva cada dato a una versión
   `migracion` y cada decisión a una versión `revision` (o `reauditoria`), y lo vigente coincide con lo de antes.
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
La persona migra una copia de la base del servidor y la compara con la original antes de desplegar:
```powershell
uv run oversaight cargar --run <run_id>
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la migración, SQL
parametrizado y que ninguna lectura devuelva una versión que no es la vigente.

## Fuera de alcance

- La interfaz y el código de revisión humana, la calculadora y la re-auditoría (09b-D07e).
- Reactivar la autonomía por grupo, o cambiarla por otro criterio.
- Embeddings y búsqueda híbrida (D09).
- Las métricas de evolución del sistema (D13).
