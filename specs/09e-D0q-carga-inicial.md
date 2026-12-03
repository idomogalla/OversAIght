# D0q · Carga inicial de la base de producción

- **Archivos:**
  - `backend/src/oversaight/cli.py` (`completar --tope-usd`, `monitorear --all`) y `completado/corrida.py`;
  - tests unitarios;
  - `deploy/README.md` (cómo se hizo la carga, para repetirla si hiciera falta), `SPECS.md` y `README.md`.
- **Depende de:** D07f (base y completado), D07g (calculadora, interfaz y trazabilidad), D0p (dos bases y
  respaldo), D01b (completado) y D0h (monitoreo).
- **Va después de:** 09d-D0p.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`. Gran parte de la Verificación la corre la persona (GPU, LLM, servidor).

## Objetivo

La persona decidió (2026-12-02) armar **una sola vez** la base de producción en una PC potente y subirla al
servidor como punto de partida:
- **Qué se rehace:** todo. Ingesta con GPU, `extraer`, `completar` con LLM y `monitorear`.
- **Qué se sube:** el archivo SQLite entero, los `runs/` de la carga y `artifacts/ingesta/`.
- **Después:** el servidor no reconstruye ni reprocesa. Los informes nuevos los procesa `tareas`, y la base se
  respalda todos los días (09d).

**Excepción única al holdout** (decisión de la persona, 2026-12-02). La carga corre en local con
`OVERSAIGHT_ENTORNO=produccion` y procesa los 39 informes del holdout. En producción se ven y forman parte de las
alertas. La excepción vale solo para esta carga:
- no se mide el holdout;
- `evaluar` corre solo sobre `dev`;
- nadie mira sus datos para ajustar nada.

Por qué el archivo y no `cargar --run`: una corrida de `completar` no se puede cargar en otra base (09c), y la
base guarda `propuesta_llm`, las versiones `llm` y `ruteo` y el monitoreo, que no se pueden regenerar sin volver
a pagar.

Resultado esperado a primera vista:
- el servidor muestra la base nueva en Producción, con datos, propuestas del LLM y alertas;
- Testing es igual;
- `oversaight-inicial.sqlite` queda en los respaldos.

## Revisión previa

Qué consultar:
- `cli.completar`, `completado/corrida.py` (el tope de `completado.yaml`) y `cli.monitorear` (hoy solo `--doc`);
- `deploy/README.md` §3 y §8;
- el estado del servidor el 2026-12-02: 8faa670 (D0l, v16), «falta ingestar».

Decisiones respondidas (2026-12-02):
1. **Local con GPU** e incluye el holdout (excepción de arriba).
2. **Tope del LLM.** `completar --tope-usd N` reemplaza el de `completado.yaml` solo en esa corrida y queda en su
   `meta.json`. La persona fija `N` después de ver la estimación.
3. **`monitorear` también.** `monitorear --all` recorre los informes extraídos que no tienen monitoreo de su
   extracción vigente, por emisor y en orden de fecha. Después lo usará `tareas` (D12, D08).
4. **Tope de gasto del monitoreo** (2026-12-02). `monitorear` lleva un tope por corrida (`tope_usd` en
   `config/sistema/agentes/monitoreo.yaml`, como el de `completado.yaml`): al alcanzarlo no llama más y la corrida
   siguiente sigue desde ahí. Para la carga inicial se sube con `monitorear --all --tope-usd N`, igual que en
   `completar`. Hoy el monitoreo solo tiene `max_pasos` por ejecución.

## Cambios

1. `completar --tope-usd N`, con el valor en `meta.json`.
2. `monitorear --all`, que saltea los informes con monitoreo de su extracción vigente y respeta los ocultos del
   entorno. `tope_usd` en `monitoreo.yaml` y `--tope-usd N` para reemplazarlo en una corrida, con el valor en
   `meta.json`.
3. `deploy/README.md`: la carga inicial como procedimiento (los pasos de la Verificación) y `scp` de la base, los
   `runs/` y `artifacts/ingesta/`.

## Criterios de aceptación

1. `completar --tope-usd` y `monitorear --tope-usd` cortan en ese tope y no en el de su YAML, y lo registran en
   `meta.json`; sin la opción, `monitorear --all` corta en el tope de `monitoreo.yaml`.
2. `monitorear --all` procesa una vez cada informe sin monitoreo y, corrido de nuevo, no llama al LLM.
3. `monitorear --all` en desarrollo no procesa el holdout ni `test`; con `OVERSAIGHT_ENTORNO=produccion` sí.

## Verificación

El agente corre `uv run ruff check` y `uv run pytest -q`. La persona sigue estos pasos.

**0. Servidor, antes.**
```bash
sudo systemctl stop oversaight-deploy.timer oversaight-tareas.timer
if systemctl cat oversaight-respaldo.timer >/dev/null 2>&1; then sudo systemctl stop oversaight-respaldo.timer; fi
jq . /srv/oversaight-datos/runs/despliegue.json; ls -la /srv/oversaight-datos/artifacts/base/
```
Antes de exportar o mover datos, esperar todo deploy, tarea o respaldo en curso como en §8 de `deploy/README.md`.
En `/srv/oversaight` ejecutar `docker compose run --rm tareas oversaight exportar --catalogo`.
Después, `scp` de `data/corpus/manifest.csv` y `cnv_salteadas.csv` del servidor a la PC (y de los PDF que falten):
el catálogo local tiene que ser el del servidor.

**1 a 5. Local, sobre `main` con 09c, 09c2, 09d y esta spec mergeadas.**
```powershell
$env:OVERSAIGHT_BASE = "F:\carga\inicial.sqlite"; $env:OVERSAIGHT_ENTORNO = "produccion"
uv run oversaight cargar --catalogo
uv run --all-packages --extra cuda oversaight ingestar --all --force
uv run --no-sync oversaight extraer --all
uv run --no-sync oversaight completar --all --tope-usd <N>   # repetir hasta que no queden pedidos
uv run --no-sync oversaight monitorear --all --tope-usd <M>   # repetir hasta que no queden informes
```
Antes de `completar`, la estimación de costo: pedidos pendientes × costo medio por pedido de EXP-004b.

**6. Controles locales.**
- `PRAGMA user_version` igual a la última migración.
- Informes por partición contra el catálogo.
- Corridas `completa` sin errores (barra lateral).
- `evaluar` solo con `dev`.

**7. Subir.** Con la web parada (`docker compose stop ui` en `/srv/oversaight`):
```powershell
scp F:\carga\inicial.sqlite oversaight@<ip-vm>:/srv/oversaight-datos/artifacts/base/oversaight.sqlite.nueva
scp -r runs/<corridas de la carga> oversaight@<ip-vm>:/srv/oversaight-datos/runs/
scp -r artifacts/ingesta oversaight@<ip-vm>:/srv/oversaight-datos/artifacts/
```
En el servidor:
- se aparta la base vieja junto con sus `-wal`, `-shm`, su directorio `.cierres` y su
  `oversaight.sqlite.antes-v<N>`, que no es de la base nueva y §8 lo ofrecería para restaurar;
- `.nueva` pasa a `oversaight.sqlite`;
- `.env` suma `OVERSAIGHT_BASE_PRUEBAS` y `OVERSAIGHT_RESPALDOS`.

El `config_hash` de la ingesta no depende del dispositivo (`device: auto`), así que el servidor reusa los
artefactos.

**8. Servidor, después.**
```bash
(
set -e
cd /srv/oversaight; git fetch origin main; git reset --hard origin/main   # el script nuevo, no el de 8faa670
sudo cp deploy/oversaight-*.service deploy/oversaight-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
bash deploy/desplegar.sh --reintentar
jq -e --arg sha "$(git rev-parse HEAD)" '.commit == $sha and (.estado // "desplegado") == "desplegado"' /srv/oversaight-datos/runs/despliegue.json || exit 1
docker compose up -d --no-build ui cloudflared
docker compose ps
docker compose run --rm tareas oversaight respaldar --inicial
docker compose run --rm tareas oversaight respaldar --pruebas
sudo systemctl enable --now oversaight-deploy.timer oversaight-respaldo.timer
)
```
Ninguna migración corre, porque la base ya está en la última versión.

**9. Control en la web.** El selector, el holdout visible solo en Producción, la bandeja y las alertas en las dos
bases, y la versión de la base en la barra lateral. `tareas` se prende cuando lo decida la persona.

Al cerrar esta spec queda hecha también la verificación en el servidor de 08f-D0o, 09-D07 y 09b-D07e.

## Fuera de alcance

- Repetir la carga: desde acá, la base de producción solo cambia por `tareas`, revisiones y migraciones que
  conservan los datos.
- Medir el holdout.
- Prender `tareas` o sumarle `monitorear` (D12, D08).
