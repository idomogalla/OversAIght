# D0n · Comandos en paralelo con un solo escritor en la base
- **Archivos** (se confirman en la revisión previa): `backend/src/oversaight/cli.py` (`extraer`, `cargar --run`),
  `completado/corrida.py` e `informe.py`, `base/__init__.py` (pragmas y la guarda de `escritura`),
  `base/escribir.py` (separar armar las filas de escribirlas), `extraccion/salida.py` (`meta`), `rutas.py`
  (`OVERSAIGHT_PROCESOS`), un módulo para el reparto entre procesos si lo usan los tres comandos, tests unitarios
  y de funcionamiento, `SPECS.md`, `ARCHITECTURE.md`, `DISTANCIA.md`, `README.md` (la variable nueva),
  `deploy/README.md` (cuántos en el servidor), `backend/src/oversaight/base/README.md` y `docs/abierto.md`.
- **Depende de:** D07a (la base y `escribir.guardar`), D01b (`completar` y su tope), D03 y D03b (router y alarmas
  B y C), D05 (filas `null`) y D0l (catálogo en la base).
- **Va después de:** 08d-D0l.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Origen (2026-12-02, 12 núcleos):* `extraer --all --force` recorre los informes uno por uno. La corrida
`20261202-010207` se cortó a los 15 min 18 s con 249 informes (`reglas` 1,7 s y `base` 2,0 s por informe; ~2,7 h
para los 2672). `completar` (`20261201-221900`, 259 informes, `concurrencia: 15`) tardó 12 min: las lecturas del
LLM ya van en hilos y manda el hilo principal, que corre las reglas (`informe.preparar`) y reescribe el informe
(`informe.cerrar`) uno por uno. Casi todo `base` es CPU fuera de la transacción (`reaplicar`, `nulos_llm`,
confianza, router, `fragmentos.armar`); dentro, el `DELETE` en cascada y los `INSERT`. Con el GIL, hacen falta procesos.

## Objetivo
`extraer`, `cargar --run` y `completar` reparten el trabajo de CPU de cada informe entre varios procesos, y uno
solo (el principal) escribe en la base y en el log de la corrida. El resultado en la base es el mismo que en
secuencial, la base no se traba (la web guarda una revisión mientras corre una reextracción) y funciona igual en
Windows (pruebas), Linux (servidor) y macOS (otra persona del equipo).

Resultado esperado a primera vista: `uv run oversaight extraer --all --force` procesa al menos el triple de
informes por minuto que hoy, y `meta.json` dice cuántos procesos usó.

## Buenas prácticas de SQLite y de procesos que sigue la spec
Consultadas el 2026-12-02; se verifican contra sqlite.org y `multiprocessing` vigentes en la revisión previa.
- **Un solo escritor.** WAL deja leer mientras alguien escribe, pero escribe uno a la vez. Los procesos de trabajo
  leen con `base.lectura()` y devuelven filas; solo el principal abre `base.escritura()`.
- **Transacciones cortas con `BEGIN IMMEDIATE`** (toma el lock de entrada, así sirve `busy_timeout`). Adentro no se
  calcula nada; nunca queda abierta mientras se espera a un proceso, al LLM o a un archivo.
- **Lecturas cortas.** Un lector abierto frena el checkpoint y el WAL crece sin tope: ningún proceso mantiene un
  cursor ni una lectura abierta entre informes.
- **Al cerrar:** `wal_checkpoint(TRUNCATE)` y `optimize`. **`synchronous`:** en WAL, `NORMAL` no corrompe ante
  un corte de luz, pero puede perder la última transacción.
- **`spawn` en los tres sistemas.** Por defecto, Windows y macOS usan `spawn`, y Linux, `fork` en 3.13
  (`forkserver` desde 3.14). `fork` copia la conexión SQLite y los hilos abiertos del principal, y puede
  trabarse; además, una falla así no aparece en las pruebas en Windows. Se usa `multiprocessing.get_context("spawn")`
  en todos: lo que cruza se tiene que poder serializar, y el proceso de trabajo vuelve a importar los módulos
  (pierde lo que se cambió en memoria, como `rutas.RAIZ` en `conftest.py`; las variables de entorno sí pasan).

## Revisión previa
Decisiones de la persona:
1. **Procesos o hilos.** *Respondida (2026-12-02): procesos* (`ProcessPoolExecutor` con contexto `spawn`). Python
   sin GIL (3.13t) no se usa: Docling, torch y pydantic no lo garantizan.
2. **Cuántos procesos.** *Respondida (2026-12-02): configurable por máquina* (la base se regenera en PC con más
   núcleos: Ryzen 5 3600 o i5-11260H, 6 núcleos y 12 hilos). Va en el entorno (`OVERSAIGHT_PROCESOS`, en el `.env`
   como `OVERSAIGHT_BASE`), no en `config/`. `--procesos N` en los tres comandos la pisa. Sin ninguna: núcleos − 1
   (`os.process_cpu_count()`), porque el principal escribe y la web usa CPU; en el servidor (Intel N150, 4
   núcleos, sin hyperthreading) da 3, pero en Docker `process_cpu_count()` no ve el límite `--cpus`: ahí la
   variable va siempre en el `.env`. En macOS cuenta también los núcleos de eficiencia. Más procesos que núcleos
   no acelera, y pasar de núcleos a hilos rinde poco (lo mide el cambio 1). `--procesos 1` es el recorrido de
   hoy. `concurrencia: 15` de `completar` no cambia: son lecturas del LLM en vuelo.
3. **`synchronous = NORMAL`** en la conexión de escritura, o `FULL` (hoy). Se decide con el cambio 1. Recomendado:
   `NORMAL` si la transacción pesa más del 20 % de `base`.
4. **Un informe por transacción.** *Respondida (2026-12-02): uno*, como hoy (juntar alarga el lock de la web).
5. **`busy_timeout`**: queda en 5 s salvo que el cambio 1 o el criterio 3 digan otra cosa.
6. **Meta de tiempo.** *Respondida (2026-12-02): el triple de informes por minuto* que `20261202-010207`, con el
   mismo corte de 15 min: no hace falta repetir el secuencial (criterio 8).
7. **`leido` en `completar`.** *Respondida (2026-12-02):* `Informe` lleva el documento entero; para no copiarlo
   entre procesos dos veces, el proceso de `cerrar` vuelve a leer el documento del disco y a correr las reglas, y
   al principal vuelve sin `leido`. Si el cambio 1 muestra que repetir las reglas pesa más que copiar, se avisa.

Para revisar:
- en `escribir.guardar`, `_filas_null` lee las correcciones de la web *dentro* de la transacción: sigue ahí, en el
  principal (si se arma afuera, una corrección guardada entre la lectura y la escritura se pierde);
- el proceso de trabajo recibe las carpetas (base, corridas, raíz) explícitas, no las deduce de `rutas`;
- en `completar`, el tope de USD se mira en el principal (un proceso de trabajo no gasta);
- los archivos por informe (`predictions/`, `reglas/`, `confianza/`, `router/`, `completado/`) los puede escribir
  el proceso de trabajo (cada uno el suyo); `eventos.jsonl`, `resumen.json` y `meta.json`, solo el principal;
- las alarmas B y C siguen en el principal; el orden de los eventos cambia (`posicion` y `total` dan el avance).

## Cambios
1. **Medir antes:** perfilar `extraer --force` sobre 20 informes `dev` con una base aparte (`OVERSAIGHT_BASE`) y
   repartir el tiempo de `base` entre `reaplicar`, `nulos_llm`, confianza, router, `fragmentos.armar` y la
   transacción; también la memoria de un proceso y el tiempo de las alarmas B y C (releen `runs/`). Cifras a
   `specs/historial.md`. Si la transacción pesa más que el resto, se avisa antes de seguir: paralelizar no la acorta.
2. Separar en `base/escribir.py` lo que arma las filas de un informe (sin escribir, con una conexión de lectura) de
   lo que las escribe en una transacción (con `_filas_null` adentro). `guardar` queda como la suma de las dos.
3. `extraer` y `cargar --run` (solo `predictions/`; las ejecuciones de `alertas/` siguen en secuencia): el proceso
   de trabajo lee la ingesta, corre las reglas y arma las filas, y devuelve filas, conteos y la duración de
   `reglas` y `base`; el principal escribe cada informe en cuanto vuelve y registra sus eventos (`corrida.etapa`
   no se usa en el proceso de trabajo). Un informe que falla allá queda con su error y sigue la corrida. Con
   Ctrl+C se cancela lo que está en cola, se escribe lo que ya volvió y corre la alarma B.
4. En `completar`, `preparar` y `cerrar` pasan a los procesos de trabajo (decisión 7); las lecturas del LLM siguen
   en hilos del principal, y `propuestas.guardar` y la escritura, en el principal.
5. `base.escritura()` se niega a abrir en un proceso de trabajo (`multiprocessing.parent_process()` no es `None`).
   Pragmas según las decisiones 3 y 5; checkpoint `TRUNCATE` y `PRAGMA optimize` al cerrar las corridas que escriben.
6. Cuántos procesos, según la decisión 2; `meta.json` de `extraer` y `completar` suma `procesos` (el reloj ya
   está en `started_at` y `finished_at`).
7. Documentación: `SPECS.md`, `ARCHITECTURE.md` (quién escribe en la base), `base/README.md` (las prácticas de
   arriba), `README.md` y `deploy/README.md` (la variable), la fila de `DISTANCIA.md`, y en `docs/abierto.md` se
   borran las dudas que esta spec cierra: «`extraer --all --force` tarda ~3,7 s…», «`completar` en paralelo: la
   duración…» y «Servidor, revisión durante una reextracción…».

## Criterios de aceptación
1. `extraer --force` sobre las fixtures con `--procesos 1` y con 3 deja la misma base (registro final,
   `pendiente`, `fragmento` y `propuesta_llm`, comparados por clave natural, sin `id`, `run_id` ni fechas) y los
   mismos archivos por informe, sin tocar nada fuera de la carpeta temporal del test.
2. Lo mismo para `cargar --run` y para `completar` con el LLM falso: mismas propuestas, mismo gasto y el mismo tope
   alcanzado en los mismos informes.
3. Durante un `extraer` en paralelo, una revisión que la web guarda con otra conexión (`revision.acciones`) entra
   sin `database is locked`.
4. Un informe que lanza un error en un proceso de trabajo queda en `eventos.jsonl` con su traceback, los demás se
   escriben y el comando sale con código 1.
5. `base.escritura()` llamada dentro de un proceso de trabajo real (no un mock) falla, y en el principal abre.
6. Al terminar una corrida que escribió, sin otro lector conectado, el archivo `-wal` queda en 0 bytes.
7. Los procesos salen de `--procesos`, si no de `OVERSAIGHT_PROCESOS`, si no de núcleos − 1, y `meta.json` trae
   los usados.
8. Medición: `extraer --all --force` con base aparte, cortado a los 15 min, procesa al menos el triple de informes
   por minuto que `20261202-010207` (249 en 15 min 18 s).

## Verificación
El agente corre, en Windows:
```powershell
uv run ruff check
uv run pytest -q
uv run oversaight extraer --doc <doc_id> --doc <doc_id> --force --procesos 2   # con OVERSAIGHT_BASE aparte
```
(prueba `spawn` desde el ejecutable de uv, que pytest no ejercita) y, para el criterio 8, `extraer --all --force`
con `$env:OVERSAIGHT_BASE` en una copia, cortado a los 15 min (anota informes escritos, procesos y reloj).

La persona corre:
- `uv run oversaight completar --doc <doc_id> …` (llama al LLM) sobre 20 informes `dev` con `--procesos 1` y con
  el valor por defecto, y pega el reloj de cada `meta.json`;
- en el servidor (Linux) y, si se puede, en macOS: `uv run pytest -q` y el mismo `extraer --procesos 2` con base
  aparte (`OVERSAIGHT_BASE=<copia> uv run oversaight extraer …` en bash o zsh), y pega la salida.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en: transacciones abiertas
mientras se espera, lecturas largas, lo que cruza entre procesos (nunca la conexión ni la clave), el tope de USD
y que nada dependa del sistema operativo (rutas, `spawn`, núcleos).

## Fuera de alcance
- `ingestar` (Docling y GPU), `monitorear`, `autonomia`, `descargar` y las ejecuciones de `alertas/` en `cargar`.
- Cambiar de motor de base (la persona eligió SQLite en D07a) o el esquema.
- Varios procesos que escriben a la vez, `BEGIN CONCURRENT` u otra rama de SQLite.
- Que la web reintente sola una migración bloqueada o la creación de una base nueva en paralelo (siguen en `docs/abierto.md`).
