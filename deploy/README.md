# Servidor

Esta guía deja el sistema funcionando en una VM: la interfaz HITL en `https://oversaight.domogalla.me`, detrás de
Cloudflare Access, y cada commit de `main` con el CI en verde desplegado solo. La cadena de informes nuevos
(descargar → ingestar → extraer) queda instalada y apagada. No incluye experimentos.

```
/srv/oversaight/          clon del repo: lo actualiza desplegar.sh, no se edita a mano
/srv/oversaight-datos/    fuera del clon y de git
  data/corpus/            manifest.csv y pdf/
  data/sistema/ground_truth/  CSV del ground truth del sistema, del Drive del grupo (solo para `evaluar`)
  artifacts/              ingesta/ (artefactos de Docling) y base/oversaight.sqlite
  runs/                   logs de cada corrida
```

| Archivo | Qué hace |
|---|---|
| `compose.yaml` (raíz) | `ui` (Streamlit), `cloudflared` (túnel) y `tareas` (perfil aparte: no arranca con `up`) |
| `desplegar.sh` | Si `origin/main` cambió y su CI pasó: `reset --hard`, `compose up -d --build` y, si hace falta, reextrae la base (§6) |
| `rutas-extraccion.txt`, `rutas-ingesta.txt` | Prefijos de archivo que hacen reextraer o marcar «falta ingestar» |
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

Desde la PC con los datos, en PowerShell (el `scp` de Windows), solo lo que usa el sistema:

```powershell
scp -r data/corpus oversaight@<ip-vm>:/srv/oversaight-datos/data/
scp -r artifacts/ingesta artifacts/base oversaight@<ip-vm>:/srv/oversaight-datos/artifacts/
```

Sin `data/corpus/manifest.csv` la interfaz no arranca: lo necesita para excluir el holdout.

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

Qué hace solo el deploy, después de levantar la imagen nueva, según el diff entre el último commit con la base al
día y `origin/main`:
- si toca `deploy/rutas-ingesta.txt`: no reextrae (fallaría: `extraer` pide la ingesta con la configuración vigente)
  y marca `falta_ingestar` (§7);
- si toca `deploy/rutas-extraccion.txt`: corre `docker compose run --rm tareas oversaight extraer --all --force`
  (unos 10 minutos de CPU), que reaplica las propuestas del LLM guardadas sin llamarlo. La interfaz nueva queda
  arriba mientras tanto;
- si no: `no_hace_falta`.

El primer deploy con este script, aunque no haya commit nuevo, solo escribe el registro con `no_hace_falta`
(la base se dejó al día en §5). El estado queda en `/srv/oversaight-datos/runs/despliegue.json` (rama, commit, título, fechas, `commit_base` y
`reextraccion` con `estado`, `inicio` y `fin`), y la barra lateral de la interfaz lo muestra. El timer no reintenta
una reextracción fallida: la reintenta el deploy siguiente, o `reextraer` (§7). El deploy y `reextraer` no corren a
la vez: el segundo espera al primero (`flock` sobre `runs/.desplegar.lock`).

```bash
cat /srv/oversaight-datos/runs/despliegue.json
```

## 7. Informes nuevos (apagado)

No lo actives todavía: todo informe que baja `descargar` hoy es del holdout, que la interfaz no muestra. Está
anotado en «Abierto» de `docs/memoria.md`, junto con las alertas.

Una corrida a mano: `sudo systemctl start oversaight-tareas`. Para que corra todos los días:
`sudo systemctl enable --now oversaight-tareas.timer`. Tiene un tope de 3 CPU para no dejar sin procesador a la
interfaz. Al final corre `completar --all`, que llama al LLM y tiene costo: pregunta solo los pedidos sin respuesta y
corta en el tope por corrida de `config/sistema/agentes/completado.yaml` (lo que falta sigue al día siguiente). Sin
`OPENROUTER_API_KEY` en el `.env`, `completar` falla y lo anterior queda hecho. Cada paso corre aunque el anterior
haya fallado en algún informe, y la corrida termina con error si alguno falló. `monitorear` no está incluido: llama
al LLM y tiene costo.

Reextraer a mano sobre el commit desplegado sirve después de una reextracción fallida o cortada (el registro
queda `fallida` o `en_curso`) o de un `falta_ingestar`. La ingesta no la corre el deploy (son horas): con
`falta_ingestar`, primero ingestá y después reextraé. Si cambió el código de la ingesta y no `docling.yaml`, ingestá
con `--force`: sin él, `ingestar` saltea lo que ya está con la configuración vigente. `reextraer` actualiza el
registro y, si termina bien, deja la base al día.

```bash
docker compose run --rm tareas oversaight ingestar --all   # solo con falta_ingestar
bash /srv/oversaight/deploy/desplegar.sh reextraer
```
