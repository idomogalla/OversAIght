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
  runs/                   logs de cada corrida
```

| Archivo | Qué hace |
|---|---|
| `compose.yaml` (raíz) | `ui` (Streamlit), `cloudflared` (túnel) y `tareas` (perfil aparte: no arranca con `up`) |
| `preparar_catalogo.py` | El servicio `catalogo` termina la carga inicial y la migración antes de que Compose arranque la web |
| `desplegar.sh` | Si `origin/main` cambió y su CI pasó: `reset --hard`, `compose up -d --build` y registra el deploy. Actualiza el código, no los datos (§6) |
| `oversaight-deploy.*` | Corre `desplegar.sh` cada 5 minutos |
| `oversaight-tareas.*` | Corre `tareas` todos los días a las 3:00. Se instala sin activar |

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
timer reintenta sin éxito: el motivo está en `docker compose logs catalogo`. Corregí el CSV y el intento
siguiente termina el deploy.

El ground truth del sistema no está en git: para correr `evaluar` en el servidor, copiá los CSV del Drive del
grupo a `/srv/oversaight-datos/data/sistema/ground_truth/` (con `scp -r`, como arriba).

## 4. Cloudflare

1. **Túnel:** Zero Trust → Networks → Tunnels → *Create a tunnel* (Cloudflared). Copiá el token. En *Public
   Hostname*: `oversaight.domogalla.me`, servicio `HTTP`, URL `ui:8501`.
2. **Access:** Zero Trust → Access → Applications → *Self-hosted*, dominio `oversaight.domogalla.me`, política
   *Allow* con *Include → Emails* de cada compañero. Login con *One-time PIN*. Sin esto, cualquiera con la URL ve
   y edita la base: Streamlit no tiene login propio.

## 5. Arrancar

`/srv/oversaight/.env` (ignorado por git, `chmod 600`):

```bash
OVERSAIGHT_DATOS=/srv/oversaight-datos
TUNNEL_TOKEN=<token del túnel>
OVERSAIGHT_PROCESOS=2   # tareas tiene 3 CPU disponibles y el principal escribe en SQLite
OPENROUTER_API_KEY=<clave de OpenRouter>   # solo para `completar` en `tareas`; tiene costo
```

```bash
cd /srv/oversaight
docker compose up -d --build
docker compose logs -f ui
```

La base copiada puede venir de un código anterior al desplegado. Antes de que entren otros, dejala al día con el
código de la imagen: `ingestar` completa solo lo que le falte a cada artefacto, y `extraer --force` reescribe cada
informe y migra el esquema. Las decisiones de revisión se conservan.

```bash
docker compose run --rm tareas oversaight ingestar --all
docker compose run --rm tareas oversaight extraer --all --force
```

## 6. Deploy automático

```bash
sudo cp /srv/oversaight/deploy/oversaight-*.service /srv/oversaight/deploy/oversaight-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now oversaight-deploy.timer
journalctl -u oversaight-deploy -f
```

Si un commit cambia estas unidades, hay que volver a copiarlas: el deploy no toca `/etc/systemd/system/`.

`ui` y `tareas` usan `OVERSAIGHT_ENTORNO=produccion`: revisión, router, vigilancia y monitoreo ven las cuatro
particiones. `ingestar --all` y `extraer --all` procesan el catálogo entero en cualquier entorno.

El deploy actualiza el código y no los datos: no reextrae ni ingesta. Al arrancar, el servicio `catalogo` aplica
las migraciones pendientes; si hay alguna, antes copia la base a `oversaight.sqlite.antes-v<N>` (`N` es la versión
previa) y borra la copia anterior: queda solo la de antes de la última migración. Si la copia falla, no migra,
Compose no levanta la web nueva y el timer reintenta. Cualquier comando que migre (la web, `extraer`, `cargar`,
`completar`) hace la misma copia.

El registro queda en `/srv/oversaight-datos/runs/despliegue.json` (rama, commit, título, fecha del commit y del
deploy), y la barra lateral muestra el commit y la versión de la base, que lee de la base misma. Un registro del
formato anterior (con `commit_base` y `reextraccion`) se sigue leyendo; el deploy que trae este script lo corre
todavía el script anterior, así que ese registro sale en el formato anterior, con `no_hace_falta`. Dos deploys no corren a la vez (`flock`
sobre `runs/.desplegar.lock`).

```bash
cat /srv/oversaight-datos/runs/despliegue.json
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

Reextraer es una acción de testing: el deploy no lo hace. Para un informe, sobre el commit desplegado:

```bash
docker compose run --rm tareas oversaight extraer --doc <doc_id> --force
```

Con `--all --force` reextrae todo (son horas). Si cambió la ingesta (`docling.yaml` o su código), primero
`docker compose run --rm tareas oversaight ingestar --all` (con `--force` si cambió el código y no `docling.yaml`).

Para volver a la base de antes de la última migración: primero se paran los timers y la web (si no, el código
nuevo la vuelve a migrar), se cambia la base por la copia y se revierte el merge en `main`. Se pierde lo que se
escribió después de la migración (revisiones incluidas): queda en `oversaight.sqlite.fallida`.

```bash
sudo systemctl stop oversaight-deploy.timer oversaight-tareas.timer
cd /srv/oversaight
docker compose stop ui
cd /srv/oversaight-datos/artifacts/base
for f in oversaight.sqlite oversaight.sqlite-wal oversaight.sqlite-shm; do [ -e "$f" ] && mv "$f" "${f/oversaight.sqlite/oversaight.sqlite.fallida}"; done
cp oversaight.sqlite.antes-v<N> oversaight.sqlite
```

Revertí el merge en `main` y, con el CI en verde, volvé a encender `oversaight-deploy.timer`: despliega el commit
anterior y levanta la web sobre la copia (ese código no conoce la migración nueva, así que no migra). Recién
después, `oversaight-tareas.timer`, si estaba encendido.

Una spec que cambia el esquema y pide reextraer (por ejemplo, la base de métricas versionadas) se aplica así:
1. apagar `oversaight-tareas.timer`;
2. mergear: el deploy copia la base, migra y levanta la web nueva;
3. reextraer una vez con `docker compose run --rm tareas oversaight extraer --all`;
4. volver a encender el timer. Si algo falla, restaurar la copia como arriba.
