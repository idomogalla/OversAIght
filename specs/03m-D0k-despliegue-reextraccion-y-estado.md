# D0k · Deploy que reextrae, estado del deploy y descarga de la base

- **Archivos:**
  - `deploy/desplegar.sh` (diff contra el commit anterior, registro del deploy, reextracción y subcomando
    `reextraer`);
  - `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt` (nuevos: las rutas que disparan cada paso);
  - `deploy/README.md` (§1 con `jq`, §6 y §7);
  - `backend/src/oversaight/rutas.py` (`despliegue()`, la ruta del registro);
  - `backend/src/oversaight/base/` (copiar la base con la API de backup de SQLite);
  - `backend/src/oversaight/revision/` (leer el registro del deploy);
  - `frontend/app.py` y, si hace falta, `frontend/componentes/estado.py` (bloque «Despliegue» y botón «Descargar
    base» en la barra lateral);
  - tests unitarios y de funcionamiento (`backend/tests/funcionamiento/test_ui_smoke.py` ya usa `AppTest`);
  - `AGENTS.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `docs/memoria.md`.
- **Depende de:** el deploy del servidor (`compose.yaml`, `deploy/`, PR #18) y D06 (`revision` y `frontend/`).
- **Va después de:** 03l. Registrada por la persona el 2026-11-29, fuera de orden: puede empezar con 03l y 04
  pendientes y no las bloquea.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que el servidor deje la base al día sola y que el equipo vea, sin entrar a la VM, qué está desplegado y en qué
estado está la base.

1. **Reextracción automática:** un merge a `main` cuyo diff toca la extracción (reglas, perfiles, escalas,
   secciones, escritura en la base) hace que `deploy/desplegar.sh`, después de levantar la imagen nueva, corra
   `docker compose run --rm tareas oversaight extraer --all --force`. Uno que toca la ingesta no la corre (son
   horas): lo marca como `falta_ingestar`. Hoy los dos casos son a mano (`deploy/README.md`, §7).
2. **Estado en la web:** la barra lateral de Streamlit (la de la izquierda, la única que tiene) muestra rama,
   commit, título del commit, cuándo se desplegó y el estado de la base: al día, reextrayendo, reextracción
   fallida o falta ingestar.
3. **Descargar la base:** un botón en la barra lateral baja el `.sqlite` entero, para consultarlo local con
   DBeaver, `sqlite3` o pandas. Reemplaza la copia que hoy se comparte por Google Drive.

Resultado esperado a primera vista: después de mergear un cambio en `config/sistema/perfiles/`, la barra lateral
dice «main · `abc1234` · <título> · desplegado hace 3 min» y, debajo, «Base: reextrayendo desde las 14:05»;
~10 minutos después, «Base: al día (reextraída 14:15)». En local, sin registro, dice «Local, sin despliegue».

## Revisión previa

Decisiones de la persona (2026-11-29, antes de escribir la spec):
1. **Qué dispara la reextracción:** una lista de rutas incluidas, `deploy/rutas-extraccion.txt`, un prefijo por
   línea. Si algún archivo de `git diff --name-only <anterior> <nuevo>` empieza con un prefijo de la lista, se
   reextrae. Partida (la cierra el test del criterio 2): `backend/src/oversaight/extraccion/`,
   `backend/src/oversaight/base/escribir.py`, `backend/src/oversaight/base/fragmentos.py`,
   `backend/src/oversaight/base/claves.py`, `backend/src/oversaight/seccionado.py`,
   `backend/src/oversaight/secciones.py`, `backend/src/oversaight/perfiles.py`,
   `backend/src/oversaight/escalas.py`, `backend/src/oversaight/numbers.py`,
   `backend/src/oversaight/documento.py`, `backend/src/oversaight/schema.py`,
   `backend/src/oversaight/catalog.py`, `config/sistema/perfiles/`, `config/sistema/escalas.yaml` y
   `config/sistema/secciones.yaml`.
2. **Que la lista no dependa de acordarse:** un test recorre los imports transitivos (solo `oversaight.*`) de
   `oversaight.extraccion.reglas` y `oversaight.base.escribir` y falla si algún módulo no está cubierto por
   `rutas-extraccion.txt`, con el mensaje «sumá <ruta> a deploy/rutas-extraccion.txt»; lo mismo para
   `oversaight.ingesta` contra `rutas-ingesta.txt`. Los YAML no aparecen en los imports: `AGENTS.md` suma una
   línea («si cambiás un archivo que cambia lo que se extrae o se ingiere y no está en `deploy/rutas-*.txt`,
   sumalo»), y el test comprueba que cada ruta listada exista.
3. **Ingesta:** `deploy/rutas-ingesta.txt` (partida: `backend/src/oversaight/ingesta/` y
   `config/sistema/docling.yaml`). Si el diff la toca, el deploy no reextrae (fallaría: `extraer` pide la
   ingesta con la configuración vigente) ni ingiere: marca `falta_ingestar`, y la barra lo muestra. La ingesta la
   corre la persona.
4. **Local:** sin registro del deploy, la barra dice «Local, sin despliegue». No llama a `git`: la imagen no trae
   `.git` (`.dockerignore`), así que en el servidor el dato sale del registro igual.
5. **Descarga de la base:** el `.sqlite` **completo, tal cual, holdout incluido**. La regla del holdout de
   `AGENTS.md` queda a cargo de quien la baja, y la barra lo dice en una línea junto al botón. La puede bajar
   cualquiera que entra por Cloudflare Access, sin control extra. Sin consola SQL en la web.

Propuestas de la spec, a confirmar en el plan:
6. **Registro del deploy:** `${OVERSAIGHT_DATOS}/runs/despliegue.json` (en el contenedor,
   `rutas.carpeta_corridas() / "despliegue.json"`; `runs/` ya está montado en `ui`). Lo escribe
   `desplegar.sh` con `jq` (se suma a `apt install` en `deploy/README.md`, §1), de forma atómica (temporal y
   `mv`). Campos: `rama` (`main`), `commit`, `titulo`, `fecha_commit`, `desplegado_en` (ISO 8601 con zona) y
   `reextraccion` con `estado` (`no_hace_falta`, `en_curso`, `ok`, `fallida`, `falta_ingestar`), `inicio` y
   `fin`. Ejemplo:
   ```json
   {"rama": "main", "commit": "4ef58b4…", "titulo": "docs(despliegue): …",
    "fecha_commit": "2026-11-29T12:10:00-03:00", "desplegado_en": "2026-11-29T12:14:03-03:00",
    "reextraccion": {"estado": "ok", "inicio": "2026-11-29T12:14:30-03:00", "fin": "2026-11-29T12:24:10-03:00"}}
   ```
7. **Orden en `desplegar.sh`:** `fetch` → CI en verde → `diff` entre `HEAD` y `origin/main` (si entraron varios
   commits entre dos pasadas del timer, el diff los cubre a todos) → `reset --hard` → `compose up -d --build` →
   registro con el estado → si hace falta, `en_curso`, `extraer --all --force` y `ok` o `fallida`. La interfaz
   nueva queda arriba mientras se reextrae.
8. **Reintento:** el timer no reintenta solo (serían 10 minutos de CPU cada 5). `deploy/desplegar.sh reextraer`
   corre solo el paso de reextracción sobre el commit desplegado y actualiza el registro. Sirve después de una
   falla, de un corte a mitad (el registro queda `en_curso` con su `inicio`) o de `ingestar --all`.
   `falta_ingestar` pasa al registro del deploy siguiente hasta que un `reextraer` termine `ok`.
9. **Concurrencia:** `extraer --force` escribe informe por informe mientras la web lee y guarda revisiones. Las
   decisiones se conservan (`decision` se liga por `doc_id`, sin clave foránea). En la verificación se guarda una
   revisión durante la reextracción; si falla por base bloqueada, va a «Abierto» y no se resuelve acá.
10. **La copia para bajar:** `sqlite3.Connection.backup` a un archivo temporal, así sale entera aunque haya una
    reextracción o una revisión escribiendo. Se arma al hacer clic, no en cada carga de la página (consultar en
    la documentación vigente de Streamlit cómo `st.download_button` difiere el armado de `data`). Nombre:
    `oversaight-<commit corto>-<AAAAMMDD-HHMM>.sqlite`, o `oversaight-local-<AAAAMMDD-HHMM>.sqlite` sin
    registro.

Respuestas de la revisión previa (la persona, 2026-11-29):
11. **Excepciones de las listas:** la clausura real de imports suma `rutas`, `registro`, `oversaight/__init__`,
    `base/__init__` (conexiones y `migrar`) y, en la ingesta, `documento`. El test exime `rutas.py`,
    `registro.py` y `oversaight/__init__.py`, que no cambian lo que se extrae ni lo que se ingiere, y deja escrito
    el motivo. `rutas-extraccion.txt` suma `backend/src/oversaight/base/__init__.py` y
    `backend/src/oversaight/base/migraciones/` (el SQL que escribe `extraer`), y `rutas-ingesta.txt` suma
    `backend/src/oversaight/documento.py`. Si el diff toca las dos listas, gana `falta_ingestar`.
12. **El diff sale de la última base al día** (cambia las decisiones 6 a 8). El registro suma `commit_base`: el
    último commit con la base al día (`ok` o `no_hace_falta`).
    - Se despliega si `origin/main` es distinto del `commit` del registro. Así se reintenta un build que falló
      después del `reset --hard`. Sin registro se despliega igual: el merge de esta spec lo despliega el script
      viejo, que no escribe registro, y el script nuevo lo escribe en su primera pasada (`no_hace_falta`).
    - El diff es `git diff --name-only --no-renames <commit_base> <nuevo>` (sin registro, `commit_base` es
      `HEAD`). Si `commit_base` no está en git, se reextrae.
    - `falta_ingestar`, `fallida` y `en_curso` cortado no se pierden: el deploy siguiente los vuelve a ver,
      porque `commit_base` no avanzó. Una `fallida` se reintenta en el deploy siguiente, no en cada pasada del
      timer.
13. **Descarga:** el `.sqlite` tal cual, con `st.download_button(data=<callable>, on_click="ignore")`. El callable
    corre al hacer clic, en otro hilo, y guarda los bytes en memoria (~360 MB). Por eso la cota pasa a
    `streamlit>=1.52`. La copia sale siempre de `rutas.base()`, nunca de la ruta escrita en la barra lateral.
14. **Lock en fila:** el deploy y `reextraer` toman un `flock` bloqueante sobre
    `${OVERSAIGHT_DATOS}/runs/.desplegar.lock`. El segundo en llegar espera a que termine el primero, así que
    nunca corren dos `extraer` a la vez. Las unidades de systemd no cambian (un oneshot no tiene timeout por
    defecto y el timer no superpone corridas).

Incongruencias a revisar:
1. `deploy/README.md` (§7) y «Abierto» de `docs/memoria.md` («Servidor, base vieja tras un deploy») dicen que la
   reextracción no se hace sola: esta spec lo cambia, y la entrada de «Abierto» se borra al cerrar.
2. `DISTANCIA.md` (fila de Docker Compose) describe el deploy sin reextracción.
3. La lista de rutas mira el diff, no el contenido: un cambio de comentario en `perfiles.py` también reextrae.
   Se acepta (son ~10 minutos de CPU y no pierde nada).

## Cambios

1. `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt` con las listas de las decisiones 1, 3 y 11.
2. `deploy/desplegar.sh`: lee las dos listas, calcula el diff desde `commit_base`, escribe el registro
   (decisiones 6, 7 y 12), corre la reextracción cuando corresponde y acepta el subcomando `reextraer`
   (decisión 8), todo bajo el lock de la decisión 14. Lee `OVERSAIGHT_DATOS` de `.env`, como `compose.yaml`.
3. `rutas.despliegue()`: `carpeta_corridas() / "despliegue.json"`.
4. `revision`: una lectura del registro que devuelve el contenido o `None` si no está.
5. `base`: una función que copia la base con `backup` a una ruta dada (decisión 10).
6. `frontend/app.py`: en la barra lateral, un bloque «Despliegue» (rama · commit corto · título; «desplegado hace
   X» con la fecha; estado de la base con `st.success`, `st.warning` o `st.error`; caché con `ttl` corto) y el
   botón «Descargar base», con la línea del holdout (decisiones 5 y 13). `pyproject.toml`: `streamlit>=1.52`.
7. `AGENTS.md`: la línea de la decisión 2 (sigue en 100 líneas o menos).
8. `deploy/README.md`: `jq` en §1; en §6, qué hace solo el deploy y el registro; en §7, `reextraer` en lugar de
   la reextracción a mano, y que la ingesta sigue a mano.
9. `SPECS.md`, `ARCHITECTURE.md` (`rutas`, `base`, `revision`, `frontend`) y la fila de Docker Compose de
   `DISTANCIA.md`.

## Criterios de aceptación

1. Cada ruta de `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt` existe.
2. Todo módulo `oversaight.*` que importan, directa o indirectamente, `oversaight.extraccion.reglas` y
   `oversaight.base.escribir` está cubierto por un prefijo de `rutas-extraccion.txt`, y los de
   `oversaight.ingesta`, por uno de `rutas-ingesta.txt`. Si falta uno, el test falla y nombra la ruta a sumar.
3. La lectura del registro devuelve `None` si no está, y sus campos si está.
4. Sin registro, la barra lateral dice «Local, sin despliegue». Con un registro de prueba muestra rama, commit
   corto, título, fecha del deploy y el estado de la base, uno por cada estado de la decisión 6 (`AppTest`).
5. La copia de la base tiene las mismas tablas y las mismas filas por tabla que el original, también si otra
   conexión tiene abierta una transacción de escritura.
6. En el servidor (lo corre la persona): el botón baja un `.sqlite` que `sqlite3` abre con
   `PRAGMA integrity_check` = `ok`.
7. En el servidor (lo corre la persona): un merge que toca `config/sistema/perfiles/` deja el registro en
   `en_curso` y después en `ok`, y la web lo muestra; uno que toca solo `frontend/` deja `no_hace_falta`; uno que
   toca `config/sistema/docling.yaml` deja `falta_ingestar` y no corre `extraer`.

## Verificación

```
uv run ruff check
uv run pytest -q
bash -n deploy/desplegar.sh
```

Esperado: sin errores de lint, la suite en verde y el script sin errores de sintaxis.

En el servidor, la persona pega la salida de los tres casos del criterio 7 y del criterio 6:

```
journalctl -u oversaight-deploy -n 50
cat /srv/oversaight-datos/runs/despliegue.json
sqlite3 <archivo bajado> "PRAGMA integrity_check"
```

Revisión independiente con el checklist de `specs/README.md`.

## Fuera de alcance

- Correr `ingestar` desde el deploy y activar `oversaight-tareas.timer`.
- El holdout de los informes nuevos (está en «Abierto») y filtrar el holdout de la descarga.
- Desplegar otras ramas que no sean `main`.
- Login propio en Streamlit, notificaciones, consola SQL en la web y subir una base desde la web.
