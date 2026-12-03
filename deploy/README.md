# Servidor

Esta guía deja el sistema funcionando en una VM: la interfaz HITL en `https://oversaight.domogalla.me`, detrás de
Cloudflare Access, y cada commit de `main` con el CI en verde desplegado solo. La cadena de informes nuevos
(descargar → ingestar → extraer) queda instalada y apagada. No incluye experimentos.

```
/srv/oversaight/          clon del repo: lo actualiza desplegar.sh, no se edita a mano
/srv/oversaight-datos/    fuera del clon y de git
  data/corpus/            manifest.csv, cnv_salteadas.csv y pdf/
  data/sistema/ground_truth/  CSV del ground truth del sistema, del Drive del grupo (solo para `evaluar`)
  artifacts/              ingesta/ (artefactos de Docling) y base/oversaight.sqlite
  respaldos/              siete copias fechadas y oversaight-inicial.sqlite
  runs/                   logs de cada corrida
```

| Archivo | Qué hace |
|---|---|
| `compose.yaml` (raíz) | `ui` (Streamlit), `cloudflared` (túnel) y `tareas` (perfil aparte: no arranca con `up`) |
| `preparar_catalogo.py` | El servicio `catalogo` termina la carga inicial y la migración antes de que Compose arranque la web |
| `desplegar.sh` | Prepara la imagen y el catálogo del commit aprobado por CI antes de sustituir la web (§6) |
| `oversaight-deploy.*` | Corre `desplegar.sh` cada 5 minutos |
| `oversaight-tareas.*` | Corre `tareas` todos los días a las 3:00. Se instala sin activar |
| `oversaight-respaldo.*` | Respalda producción todos los días a las 02:30 desde la carga inicial |

## 1. La VM (Proxmox)

Debian 13, 4 vCPU con **tipo de CPU `host`** (torch necesita AVX2, que `kvm64` no expone), 8 GB de RAM o más y
60 GB de disco. La primera build baja torch y los modelos de Docling: tarda.

```bash
sudo apt install git curl gh jq
curl -fsSL https://get.docker.com | sudo sh
sudo useradd -m -G docker oversaight
sudo mkdir -p /srv/oversaight /srv/oversaight-datos/data /srv/oversaight-datos/artifacts /srv/oversaight-datos/runs
sudo chown -R oversaight: /srv/oversaight /srv/oversaight-datos
```

`/srv/oversaight-datos` va en el disco local de la VM (ext4 o ZFS), no en un recurso de red montado
(NFS, SMB/CIFS): SQLite en modo WAL necesita un sistema de archivos local, y las horas de fin pendientes
(`<base>.cierres/`) se publican con un enlace duro.

## 2. El repo (privado)

Como `oversaight`, con un token *fine-grained* de GitHub solo para este repo, con permisos de lectura de
**Contents** y **Actions**. `gh` lo usa para clonar, para `git fetch` y para leer el estado del CI:

```bash
sudo -iu oversaight
gh auth login --with-token < token.txt ; rm token.txt
gh auth setup-git
gh repo clone idomogalla/OversAIght /srv/oversaight
```

## 3. Los datos

Para instalar el servidor por primera vez, desde la PC con los datos, en PowerShell (el `scp` de Windows), solo lo que usa el sistema:

```powershell
scp -r data/corpus oversaight@<ip-vm>:/srv/oversaight-datos/data/
scp -r artifacts/ingesta artifacts/base oversaight@<ip-vm>:/srv/oversaight-datos/artifacts/
```

La base del servidor manda. «Descargar base» crea una copia local para consultar o probar. La descarga de la CNV
y las correcciones de catálogo se hacen contra la base del servidor. Los cambios de esquema llegan por migración.

Antes del primer despliegue con catálogo en SQLite, reclasificá el `manifest.csv` del servidor según
[`docs/particion.md`](../docs/particion.md). Deben quedar los 39 sorteados en `holdout` y los demás que antes
estaban en `holdout` pasan a `produccion`. Conservá ambos CSV en `/srv/oversaight-datos/data/corpus/`.
Se hace una sola vez, antes del merge (después, el timer despliega solo), con el `python3` del servidor:

```bash
cp /srv/oversaight-datos/data/corpus/manifest.csv ~/manifest.antes.csv
python3 - <<'EOF'
import csv, re
lista = open("/srv/oversaight/docs/particion.md", encoding="utf-8").read()
holdout = set(re.findall(r"^\| \d+ \| `([^`]+)`", lista, re.M))
assert len(holdout) == 39, len(holdout)
ruta = "/srv/oversaight-datos/data/corpus/manifest.csv"
with open(ruta, encoding="utf-8", newline="") as f:
    lector = csv.DictReader(f)
    columnas, filas = lector.fieldnames, list(lector)
for fila in filas:
    if fila["split"] == "holdout" and fila["doc_id"] not in holdout:
        fila["split"] = "produccion"
with open(ruta, "w", encoding="utf-8", newline="") as f:
    escritor = csv.DictWriter(f, columnas, lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(filas)
print({s: sum(f["split"] == s for f in filas) for s in ("dev", "test", "holdout", "produccion")})
EOF
```

Tienen que quedar 39 en `holdout`; si no, restaurá la copia `~/manifest.antes.csv` y revisá el CSV.

Compose arranca el servicio `catalogo` con la imagen nueva. Si la tabla falta o está vacía, ejecuta
`oversaight cargar --catalogo`; con filas existentes aplica solo las migraciones pendientes. La interfaz arranca
cuando ese paso termina bien. Un despliegue posterior usa el catálogo que ya contiene la base. Si `catalogo`
falla (un CSV inválido o un informe de la base sin su fila en el CSV), la interfaz nueva no arranca y el
deploy queda fallido. Consultá `journalctl -u oversaight-deploy.service` o la salida del intento manual,
corregí la causa y reintentá: con el botón «Reintentar despliegue» de la barra lateral o con
`bash deploy/desplegar.sh --reintentar`.

El ground truth del sistema no está en git: para correr `evaluar` en el servidor, copiá los CSV del Drive del
grupo a `/srv/oversaight-datos/data/sistema/ground_truth/` (con `scp -r`, como arriba).

## 4. Cloudflare

1. **Túnel:** Zero Trust → Networks → Tunnels → *Create a tunnel* (Cloudflared). Copiá el token. En *Public
   Hostname*: `oversaight.domogalla.me`, servicio `HTTP`, URL `ui:8501`.
2. **Access:** Zero Trust → Access → Applications → *Self-hosted*, dominio `oversaight.domogalla.me`, política
   *Allow* con *Include → Emails* de cada compañero. Login con *One-time PIN*. Sin esto, cualquiera con la URL ve
   y edita la base: Streamlit no tiene login propio.

## 5. Arrancar

Para el servidor que todavía está en v16, seguí la transición de §8 antes de arrancar la web o habilitar los
timers. Los comandos de arranque suponen que la base ya está preparada para la imagen.

`/srv/oversaight/.env` (ignorado por git, `chmod 600`):

```bash
OVERSAIGHT_DATOS=/srv/oversaight-datos
OVERSAIGHT_BASE_PRUEBAS=/app/artifacts/base/pruebas.sqlite
OVERSAIGHT_RESPALDOS=/srv/oversaight-datos/respaldos
TUNNEL_TOKEN=<token del túnel>
OVERSAIGHT_PROCESOS=2   # tareas tiene 3 CPU disponibles y el principal escribe en SQLite
OPENROUTER_API_KEY=<clave de OpenRouter>   # solo para `completar` en `tareas`; tiene costo
```

```bash
cd /srv/oversaight
OVERSAIGHT_COMMIT="$(git rev-parse HEAD)" docker compose up -d --build
docker compose logs -f ui
```

El build graba el SHA en `/app/COMMIT_IMAGEN` en la imagen compartida por `ui`, `catalogo` y `tareas`.
El timer actual pasa el SHA como argumento. Si el primer deploy arranca con el script anterior, la etapa
`revision` lee el HEAD del clon en ese mismo build. El build exige que el argumento y el checkout coincidan
cuando cuenta con ambas fuentes. En un archivo de fuentes o worktree con el directorio Git fuera del
contexto, pasá el argumento explícito como en el comando de arriba.

La carga inicial procesa todos los informes una vez y sube la base SQLite completa, con sus extracciones,
propuestas del LLM y revisiones. En los arranques siguientes, `catalogo` prepara esa misma base antes de que
arranque la web. La barra lateral muestra el último intento de deploy y la versión de la base elegida.
La ruta de Testing es interna al contenedor y queda en el volumen de artefactos. La de respaldos es una
carpeta del host que `tareas` monta en `/app/respaldos`. En las pestañas superiores Producción muestra todos los informes y
Testing oculta el holdout. La cabecera identifica la base por nombre, color e icono y muestra su ubicación en la VM
y en el contenedor. Con el ejemplo de arriba, producción está en `/srv/oversaight-datos/artifacts/base/oversaight.sqlite`
y Testing en `/srv/oversaight-datos/artifacts/base/pruebas.sqlite`. Consultas, revisiones y descarga usan esa selección.
El archivo descargado contiene la base completa. La ruta libre solo está disponible en local.

## 6. Deploy automático

```bash
sudo cp /srv/oversaight/deploy/oversaight-*.service /srv/oversaight/deploy/oversaight-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now oversaight-deploy.timer
journalctl -u oversaight-deploy -f
```

Si un commit cambia estas unidades, hay que volver a copiarlas: el deploy no toca `/etc/systemd/system/`.

`tareas` usa `OVERSAIGHT_ENTORNO=produccion` y ve las cuatro particiones. La revisión web usa la base de
cada sesión. `ingestar --all` y `extraer --all` procesan el catálogo entero en cualquier entorno.

El deploy actualiza el código. Al arrancar, el servicio `catalogo` aplica las migraciones pendientes. Si la
versión previa `N` es mayor que cero, primero guarda `oversaight.sqlite.antes-v<N>`. Cuando la copia está
completa, borra el respaldo previo y aplica todas las migraciones pendientes en una sola transacción.
El bloqueo abarca la copia y las migraciones, por lo que otro comando concurrente conserva la copia del
estado anterior a la primera. El script construye la imagen candidata y prepara el catálogo antes de recrear
la web. Si la copia o la migración falla, la interfaz anterior sigue disponible y tareas conserva su imagen.
El timer registra el fallo y espera un reintento manual para ese commit. Cualquier comando que migre (la web, `extraer`, `cargar`,
`completar`) hace la misma copia.

El registro queda en `/srv/oversaight-datos/runs/despliegue.json` (rama, commit, título, fecha del commit y del
deploy). La barra lateral también puede leer un registro anterior que tenga `commit_base` y `reextraccion`.
Deploy, tareas y respaldo esperan el mismo `flock` sobre `runs/.desplegar.lock`; mientras corre un deploy,
tareas espera. Si el último intento falló, el timer de tareas pospone el trabajo hasta un despliegue exitoso.
El respaldo diario sigue disponible. Un fallo registra SHA, hora, estado `fallido` y el paso: `imagen` (no
se construyó), `migracion` (falló `catalogo`; la base no cambió) o `web` (la base ya quedó migrada, pero no se
pudo reemplazar la web ni etiquetar la imagen). En `web` sigue sirviendo la web anterior sobre el esquema nuevo
y puede fallar: la barra lateral lo avisa en rojo. El siguiente commit con CI aprobado se despliega
normalmente. Para repetir el SHA fallido después de corregir la causa, usá «Reintentar despliegue» en la barra
lateral. La web no tiene acceso a Docker: deja `runs/despliegue.reintentar` y el timer lo toma en su próxima
pasada (5 minutos como máximo) como un `--reintentar`. A mano:

```bash
cat /srv/oversaight-datos/runs/despliegue.json
cd /srv/oversaight
bash deploy/desplegar.sh --reintentar
```

## 7. Informes nuevos (apagado)

El timer queda apagado hasta que la persona lo active. Los informes nuevos desde el corte se incorporan a
`produccion` y aparecen en la interfaz del servidor.

Una corrida a mano: `sudo systemctl start oversaight-tareas`. Para que corra todos los días:
`sudo systemctl enable --now oversaight-tareas.timer`. Tiene un tope de 3 CPU para no dejar sin procesador a la
interfaz. Al final corre `completar --all`, que llama al LLM y tiene costo: pregunta solo los pedidos sin respuesta y
corta en el tope por corrida de `config/sistema/agentes/completado.yaml` (lo que falta sigue al día siguiente). Sin
`OPENROUTER_API_KEY` en el `.env`, `completar` falla y lo anterior queda hecho. Cada paso corre aunque el anterior
haya fallado en algún informe, y la corrida termina con error si alguno falló. `monitorear` no está incluido: llama
al LLM y tiene costo.

## 8. Reextraer y restaurar (a mano)

Desde la carga inicial, habilitá `oversaight-respaldo.timer` con
`sudo systemctl enable --now oversaight-respaldo.timer`. Corre a las 02:30, hora de la VM.
`journalctl -u oversaight-respaldo.service` muestra el resultado. Se guardan las últimas siete
ejecuciones, incluso si varias caen el mismo día, y la primera copia `oversaight-inicial.sqlite`.
Los respaldos residen en el mismo disco que producción.

Para regenerar Testing, usá «Regenerar Testing» en la barra lateral de esa pestaña. El botón copia
Producción tal como está, sin bloquearla, y funciona aunque Testing falte o esté rota. Las lecturas abiertas
pueden seguir; las revisiones de Testing duran hasta la próxima regeneración. Desde el clon del servidor,
`respaldar --pruebas` hace lo mismo a partir de un respaldo nuevo:

```bash
bash deploy/con-bloqueo.sh docker compose run --rm tareas oversaight respaldar --pruebas
```

Para probar un cambio de reglas, usá «Descargar base» y trabajá en el clon local con los artefactos de ingesta
del informe. Desde la raíz, en PowerShell, reemplazá la ruta por la de la copia descargada y el identificador
por el de un informe de `dev`:

```powershell
$env:OVERSAIGHT_BASE = (Resolve-Path -LiteralPath '.\copia-testing.sqlite' -ErrorAction Stop).Path
uv run --no-sync oversaight extraer --doc 'ID_DEL_INFORME_DEV' --force
```

La reextracción crea UUID nuevos. Las revisiones anteriores siguen asociadas a los UUID de la extracción
previa. Si después se ejecuta `completar`, reutiliza las propuestas guardadas del informe cuando coincide la
huella del pedido. Un pedido nuevo puede generar costo.

Si una migración falla, primero corregí hacia adelante. Cuando haga falta volver atrás, identificá la copia
previa a la migración o un respaldo diario compatible y cerrá los procesos manuales que escriban en la base.
Ejecutá el bloque como root en Bash (`sudo -i`) para poder leer el respaldo privado del
contenedor. En el directorio `fallida.*` quedarán las escrituras posteriores a la migración, incluidas las
revisiones.

```bash
(
  set -e
  systemctl stop oversaight-deploy.timer oversaight-tareas.timer oversaight-respaldo.timer
  for servicio in oversaight-deploy.service oversaight-tareas.service oversaight-respaldo.service; do
    while true; do
      estado=$(systemctl show --property=ActiveState --value "$servicio")
      case "$estado" in inactive|failed) break ;; esac
      sleep 2
    done
  done
  cd /srv/oversaight
  docker compose stop ui
  cd /srv/oversaight-datos/artifacts/base
  read -erp 'Ruta del respaldo antes-v o del respaldo diario: ' respaldo
  [[ -f "$respaldo" && ! "$respaldo" -ef oversaight.sqlite ]]
  nombre=$(basename -- "$respaldo")
  [[ "$nombre" =~ ^oversaight\.sqlite\.antes-v[0-9]+$ || "$nombre" =~ ^oversaight-([0-9]{8}-[0-9]{6}-[0-9]{6}|inicial)\.sqlite$ ]]
  fallida=$(mktemp -d fallida.XXXXXX)
  cp -- "$respaldo" "$fallida/restaurada"
  python3 - "$fallida/restaurada" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + "?mode=ro", uri=True) as con:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version < 1 or con.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        sys.exit("El respaldo no pasó el control de versión e integridad.")
    con.execute("SELECT cuit FROM emisor LIMIT 0")
    print(f"Respaldo verificado, esquema v{version}")
PY
  for f in oversaight.sqlite oversaight.sqlite-wal oversaight.sqlite-shm oversaight.sqlite.cierres; do
    if [ -e "$f" ]; then mv -- "$f" "$fallida/"; fi
  done
  mv -- "$fallida/restaurada" oversaight.sqlite
)
```

Con la copia restaurada y los timers apagados, revertí únicamente el PR de la migración problemática.
Conservá los cambios del deploy sin reextracción y de producción/testing. Publicá el commit compatible en
`main`. Cuando pase CI, volvé a encender `oversaight-deploy.timer`. Comprobá el commit y la versión en
la web antes de reactivar el respaldo diario y, si estaba activo, el timer de tareas.

**Transición al esquema v17.** El cambio de deploy, las métricas versionadas y la revisión llegaron juntos en
el PR #40. La migración 17 crea tablas de extracción vacías y se detiene si encuentra decisiones humanas o
propuestas del LLM en v16. Para esta transición, ambos timers quedan apagados hasta la carga inicial: se prepara
la base completa en local, se sube al servidor, se trae el script nuevo antes de desplegar y se comprueban el
commit y la versión en la web. El timer de tareas se activa cuando lo decida la persona.
