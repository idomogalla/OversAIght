# D0p · Base de producción, base de testing y respaldo diario

- **Archivos:**
  - `backend/src/oversaight/rutas.py`, `base/__init__.py`, `base/catalogo.py` y `cli.py` (comando `respaldar`);
  - `frontend/app.py` y `frontend/componentes/estado.py` (selector de base);
  - `compose.yaml`, `deploy/desplegar.sh`, `deploy/oversaight-tareas.service` y `deploy/oversaight-respaldo.*`
    (nuevos);
  - tests unitarios y de funcionamiento;
  - `deploy/README.md`, `README.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md` y `backend/src/oversaight/base/README.md`.
- **Depende de:** D0o (copia antes de migrar, deploy sin reextracción), D0l (catálogo y holdout por entorno) y
  D06 (interfaz web).
- **Va después de:** 09c2-D07g.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Hoy el servidor tiene una sola base. Lo único que la respalda es la copia `antes-v<N>` de la versión anterior al último lote de migraciones. La
persona decidió (2026-12-02) que la base de producción **no se reconstruye más**: lo que guarda tiene costo (LLM,
revisiones, monitoreo). Desde la carga inicial (09e):
- **Producción** muestra el sistema, con el holdout visible: forma parte de las alertas.
- **Testing** es una copia de producción para trabajar las specs que quedan. Se regenera a mano, con un comando,
  desde un respaldo nuevo de producción. En la web oculta el holdout, como en desarrollo.
- **Respaldo diario** en la VM: los últimos 7, más la base inicial, que no se borra nunca. Sirve para volver atrás
  si un push a `main` rompe la base.
- **Una sola web con selector** Producción / Testing en la barra lateral.

Resultado esperado a primera vista:
- la barra lateral elige entre Producción y Testing, y Testing se ve distinta (aviso fijo de color);
- `oversaight respaldar` deja la copia del día y rota;
- `oversaight respaldar --pruebas` deja testing igual a producción;
- un deploy cuya migración falla queda registrado como fallido y no se reintenta cada 5 minutos.

## Revisión previa

Qué consultar:
- `rutas.base` y `rutas.produccion`, `catalogo.ocultos`;
- `frontend/app.py` (`_barra_lateral`: hoy un campo de texto libre deja abrir cualquier ruta, también en el
  servidor);
- `base.copiar` y `_respaldar`;
- `desplegar.sh` y las unidades de `deploy/`;
- `deploy/README.md` §6 y §8.

Decisiones respondidas (2026-12-02):
1. **Una web con selector**, no dos servicios. El selector aparece si `OVERSAIGHT_BASE_PRUEBAS` está definida.
   El campo de texto libre queda solo en local (sin `OVERSAIGHT_ENTORNO`).
2. **El holdout depende de la base elegida.** Se ve en Producción. En Testing se oculta aunque el contenedor tenga
   `OVERSAIGHT_ENTORNO=produccion`. Hay que ver en la revisión cómo llega el entorno de la sesión a
   `catalogo.ocultos` sin tocar cada consulta (por ejemplo, un parámetro de la conexión o de `inicializar_base`).
3. **Testing se regenera a mano.** No se pisa sola: lo que se prueba en ella dura hasta la próxima regeneración.
4. **Respaldo diario en la VM**, en `OVERSAIGHT_RESPALDOS` (`/srv/oversaight-datos/respaldos/`): los últimos 7 y
   `oversaight-inicial.sqlite`. No hay copia fuera de la VM: si se pierde el disco, se pierde todo (riesgo aceptado).

A decidir en la revisión:
- si `respaldar --pruebas` usa el último respaldo o hace uno nuevo (propuesta: uno nuevo, que también rota);
- el formato del nombre (propuesta: `oversaight-AAAAMMDD-HHMM.sqlite`).

## Cambios

1. **Dos bases.**
   - `rutas.base_pruebas()` lee `OVERSAIGHT_BASE_PRUEBAS`.
   - La sesión de la web elige una de las dos, y el entorno de esa sesión (producción o desarrollo) sale de la
     base elegida.
2. **Selector en `frontend/app.py`.** El campo de texto libre queda solo sin `OVERSAIGHT_ENTORNO`. En Testing, un
   aviso fijo de color. «Descargar base» descarga la base elegida.
3. **`oversaight respaldar`** (CLI).
   - Antes de copiar producción con `base.copiar`, recupera en ella los cierres pendientes de la 09c2.
     Deja la copia en `OVERSAIGHT_RESPALDOS` y borra las más viejas hasta dejar 7.
   - `--inicial` la guarda como `oversaight-inicial.sqlite`, que la rotación no toca.
   - `--pruebas` además la copia sobre `OVERSAIGHT_BASE_PRUEBAS` con un temporal y un `replace` atómico, y borra
     sus `-wal` y `-shm` viejos. Aparta los cierres pendientes de la copia de testing reemplazada.
4. **Unidades de systemd.** `oversaight-respaldo.service` y `.timer` corren todos los días a las 2:30
   (`docker compose run --rm tareas oversaight respaldar`). `tareas` y respaldo toman el mismo `flock` que el
   deploy.
5. **`desplegar.sh`.** Si `compose up` falla, escribe en `despliegue.json` `estado: fallido` con el commit y la
   hora, y no vuelve a intentar ese commit. `desplegar.sh --reintentar` lo fuerza. La barra lateral muestra el
   fallo.
6. **Test de datos que se conservan.** Una base en la última migración, con una fila en cada tabla con datos:
   `catalogo`, `cnv_salteada`, `emisor`, `ejecucion`, `metrica`, `calificacion`, `factor`, `propuesta_llm`,
   `monitoreo` y `monitoreo_causa`. Aplicar las migraciones nuevas no le quita filas. Lo ejecuta toda migración
   futura.
7. **`deploy/README.md`.**
   - Las dos bases, el selector y el `.env` (`OVERSAIGHT_BASE_PRUEBAS`, `OVERSAIGHT_RESPALDOS`).
   - Regenerar testing: `docker compose run --rm tareas oversaight respaldar --pruebas`.
   - El respaldo diario y cómo restaurar uno.
   - Ampliar la restauración de §8 al respaldo diario:
     - primero se corrige hacia adelante;
     - si hay que volver atrás, se revierte solo el PR que trajo la migración, nunca el de D0o ni el de esta spec,
       y se restaura `antes-v<N>` o el respaldo del día.
   - En §6, el aviso de que `tareas` no corre durante un deploy.

## Criterios de aceptación

1. Con `OVERSAIGHT_BASE_PRUEBAS` definida, la barra lateral ofrece las dos bases. En Producción el holdout se ve y
   en Testing no, sobre la misma copia.
2. Con `OVERSAIGHT_ENTORNO=produccion` no hay campo de ruta libre; sin él, sí.
3. `respaldar` nueve veces deja 7 copias más la inicial, y cada copia abre con la versión de la base.
4. `respaldar --pruebas` deja testing con las mismas filas que producción, aunque testing tuviera escrituras
   propias y una conexión de lectura abierta.
5. Un `compose up` que falla deja `estado: fallido` y la corrida siguiente no lo reintenta; `--reintentar` sí.
6. `oversaight-tareas.service` y `oversaight-respaldo.service` toman el lock de `desplegar.sh`.
7. Una migración de prueba que borra filas de una tabla con datos hace fallar el test del cambio 6.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona, en local:
```powershell
$env:OVERSAIGHT_BASE_PRUEBAS = "artifacts/base/pruebas.sqlite"
uv run oversaight respaldar --pruebas
uv run --no-sync streamlit run frontend/app.py
```
En el servidor lo comprueba la carga inicial (09e). Revisión independiente con subagentes (checklist de
`specs/README.md`), con foco en que ninguna escritura de la web vaya a la base que no está elegida.

## Fuera de alcance

- Copias fuera de la VM (Drive, otra máquina).
- Restaurar un respaldo de forma automática.
- Desplegar una rama distinta de `main` sobre testing.
- La carga inicial (09e).
