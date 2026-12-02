# D0o · Deploy sin reextracción y con respaldo de la base

- **Archivos:**
  - `backend/src/oversaight/base/__init__.py` (respaldo en `migrar`);
  - `deploy/desplegar.sh`, `deploy/README.md`;
  - `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt` (se borran);
  - `frontend/app.py` y `frontend/componentes/estado.py` (el estado del deploy en la barra lateral);
  - tests unitarios y de funcionamiento;
  - `backend/src/oversaight/AGENTS.md` (la regla de las listas), `ARCHITECTURE.md`, `SPECS.md` y `DISTANCIA.md`.
- **Depende de:** D0l (catálogo en la base y `preparar_catalogo.py`).
- **Va después de:** 08d-D0l.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Hoy cada deploy del servidor hace dos cosas con la base, sin respaldo:
- el servicio `catalogo` aplica las migraciones pendientes antes de levantar la web;
- si el cambio toca un archivo de `deploy/rutas-extraccion.txt`, `desplegar.sh` corre
  `extraer --all --force` sobre todos los informes; si toca `deploy/rutas-ingesta.txt`, marca `falta_ingestar`.

La persona decidió (2026-12-02) que el deploy actualiza el código y no los datos: reextraer es manual y de
testing. Además, D07 trae una migración que borra y transforma tablas. Esta spec va antes, en un deploy propio,
para que cuando llegue D07:
- el script que corre en el servidor ya no reextraiga (el deploy de un commit corre el script del anterior);
- haya una copia de la base anterior a la migración, para volver atrás.

Resultado esperado a primera vista:
- desplegar un cambio de reglas no toca los datos de la base;
- desplegar un commit con una migración nueva deja `oversaight.sqlite.antes-v<N>` junto a la base, donde `N` es
  la versión previa;
- la barra lateral de la web muestra el commit desplegado y la versión de la base, sin estado de reextracción.

## Revisión previa

Qué consultar: `deploy/README.md` (§5 a §7), `desplegar.sh`, `preparar_catalogo.py`, `compose.yaml`,
`base.copiar` y `base.migrar` (`backend/src/oversaight/base/__init__.py`) y `frontend/app.py`.

Decisiones respondidas (2026-12-02):
1. **El deploy no reextrae ni marca `falta_ingestar`.** Se borran las dos listas, la función `reextraer` y el
   subcomando `desplegar.sh reextraer`. Reextraer un informe es un comando a mano (`oversaight extraer --doc
   <doc_id> --force`), documentado en `deploy/README.md` como acción de testing.
2. **Respaldo antes de migrar, dentro de `base.migrar`** (no solo en `preparar_catalogo.py`): migran también la
   web, `extraer`, `cargar`, `completar`, `monitorear`, la revisión y la restauración del catálogo, y en local
   cualquiera de ellos puede encontrar la base atrasada. Copia con `base.copiar` solo si hay migraciones
   pendientes y la base no está vacía (versión 0). Si la copia falla, no migra y sale con error: en el servidor,
   Compose no levanta la web nueva y el timer reintenta.
3. **Solo la copia previa.** Se conserva una sola copia, la de antes de la última migración: al hacer una nueva, se
   borra la anterior, después de que la nueva quedó completa.

4. **`despliegue.json`** pierde `reextraccion` y `commit_base`, sin campos nuevos: la barra lateral lee la versión
   de la base misma.

## Cambios

1. `desplegar.sh`: tras el `compose up`, registra el deploy y termina; sin diff contra `commit_base`, sin
   reextracción y sin `falta_ingestar`.
2. `base.migrar`: si hay migraciones pendientes y la versión es mayor que 0, copia la base a
   `<base>.antes-v<N>`, borra la copia anterior si había otra y recién después migra.
3. Se borran `deploy/rutas-extraccion.txt` y `deploy/rutas-ingesta.txt`, la regla de
   `backend/src/oversaight/AGENTS.md` que pide sumarles archivos y los tests que la exigen.
4. `frontend/`: la barra lateral muestra el commit desplegado y la versión de la base, sin los estados de
   reextracción.
5. `deploy/README.md`: sin reextracción automática; cómo reextraer un informe a mano, cómo restaurar la copia y
   el orden para desplegar D07 y D07e (ver «Verificación» de 09-D07).

## Criterios de aceptación

1. Con una base atrasada, migrar deja una sola copia, la de la versión anterior, y la base migrada.
2. Con la base al día o vacía, migrar no copia nada.
3. Si la copia falla, la base queda sin migrar y el proceso sale con error.
4. `desplegar.sh` no contiene ningún camino que llame a `extraer`, y `deploy/` no tiene las listas.
5. La barra lateral muestra commit y versión de la base con un `despliegue.json` del formato nuevo, y no falla
   con uno del formato anterior.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona, en el servidor, antes del merge comprueba que el `commit_base` del registro esté en el clon (si no, el
script anterior reextraería todo al desplegar este commit; en ese caso, borrarlo del registro):
```bash
git -C /srv/oversaight cat-file -e "$(jq -r '.commit_base // empty' /srv/oversaight-datos/runs/despliegue.json)^{commit}"
```
Después de que el timer despliegue el merge:
```bash
jq . /srv/oversaight-datos/runs/despliegue.json
ls -la /srv/oversaight-datos/artifacts/base/
```
Tiene que ver el commit nuevo, ninguna reextracción en curso y, si el commit traía migraciones, la copia
`antes-v<N>`. Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que el script
del commit anterior, al desplegar este, no reextraiga.

## Fuera de alcance

- La migración de D07 y el cambio de esquema.
- Las tareas diarias (`oversaight-tareas.timer`): siguen procesando solo los informes nuevos.
- Restaurar una copia de forma automática.
