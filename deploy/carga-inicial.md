# Carga inicial desde v16 o v17

Ejecutá los bloques en orden. Cada bloque de VM se guarda en un archivo y corre como root con
`sudo bash <archivo>` (por ejemplo `nano ~/bloque1.sh`, pegar y `sudo bash ~/bloque1.sh`): un error corta el
script y no la sesión SSH. Git y GitHub CLI corren bajo la cuenta `oversaight`. Los de PC usan una misma
ventana de PowerShell 5.1: cada bloque se guarda como `.ps1` fuera del repo y se ejecuta con punto, por ejemplo
`. E:\bloques\2b.ps1`. Así un error frena el bloque entero y sus variables quedan para el siguiente; pegado
línea por línea, un `throw` corta solo esa línea. Si la política lo impide, antes:
`Set-ExecutionPolicy -Scope Process Bypass`. La persona corre Docker, GPU, CNV y LLM.
Reservá espacio en la PC y en el disco de la VM para el corpus, las dos generaciones de artefactos, el paquete
y las copias SQLite. Mantené cerrados los procesos manuales que escriben y coordiná que nadie revise informes
desde el primer bloque hasta habilitar la nueva instalación.

## 1. VM antes del merge

El servidor quedó en `679796e`, no en v16. Este bloque deshabilita los timers también
ante un reinicio. Espera los servicios en curso antes de parar la web. El directorio privado `carga-09e`
conserva el estado anterior. Si ya existe, retomá desde el último paso comprobado.

```bash
set -euo pipefail
cd /srv/oversaight
d=/srv/oversaight-datos
s=$d/carga-09e
g() { sudo -Hu oversaight git -C /srv/oversaight "$@"; }
test "$(sed -n 's/^OVERSAIGHT_DATOS=//p' .env | tail -1)" = "$d"
test -z "$(g status --porcelain --untracked-files=no)"
test ! -e "$s"
mkdir -m 700 "$s"
mkdir -m 700 "$s/antes"
for nombre in deploy tareas respaldo; do
  u=oversaight-$nombre
  if systemctl cat "$u.timer" >/dev/null 2>&1; then
    systemctl is-enabled "$u.timer" > "$s/antes/$nombre.estado" || true
    systemctl disable --now "$u.timer"
    while [[ $(systemctl show -p ActiveState --value "$u.service") != @(inactive|failed) ]]; do sleep 2; done
  fi
done
docker compose stop cloudflared ui
g rev-parse HEAD > "$s/antes/commit"
docker image tag "$(docker inspect -f '{{.Image}}' "$(docker compose ps -aq ui)")" oversaight-ui:antes-09e
cp -p .env "$s/antes/env"
cp -p "$d/runs/despliegue.json" "$s/antes/despliegue.json"
mkdir "$s/antes/unidades"
for unidad in /etc/systemd/system/oversaight-{deploy,tareas,respaldo}.{service,timer}; do
  if [[ -e "$unidad" || -L "$unidad" ]]; then cp -a "$unidad" "$s/antes/unidades/"; fi
done
jq '{commit, estado, reextraccion}' "$s/antes/despliegue.json"
df -h "$d"
docker compose run --rm --no-deps tareas oversaight exportar --catalogo
# Reclasificación pendiente desde D0l (deploy/README.md): solo los 39 sorteados quedan en holdout.
m=$d/data/corpus/manifest.csv
if [[ ! -e "$s/antes/manifest.exportado.csv" ]]; then cp -p "$m" "$s/antes/manifest.exportado.csv"; fi
python3 - "$m" /srv/oversaight/docs/particion.md <<'PY'
import csv, re, sys
holdout = set(re.findall(r"^\| \d+ \| `([^`]+)`", open(sys.argv[2], encoding="utf-8").read(), re.M))
assert len(holdout) == 39, len(holdout)
with open(sys.argv[1], encoding="utf-8", newline="") as f:
    lector = csv.DictReader(f)
    columnas, filas = lector.fieldnames, list(lector)
assert holdout <= {f["doc_id"] for f in filas if f["split"] == "holdout"}, "faltan sorteados en el catálogo"
for fila in filas:
    if fila["split"] == "holdout" and fila["doc_id"] not in holdout:
        fila["split"] = "produccion"
with open(sys.argv[1], "w", encoding="utf-8", newline="") as f:
    escritor = csv.DictWriter(f, columnas, lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(filas)
cuenta = {s: sum(f["split"] == s for f in filas) for s in ("dev", "test", "holdout", "produccion")}
print("Particiones:", cuenta)
assert cuenta["holdout"] == 39
PY
python3 - "$d/artifacts/base/oversaight.sqlite" "$s/antes/ensayo.sqlite" <<'PY'
import sqlite3, sys
from pathlib import Path
from contextlib import closing
with closing(sqlite3.connect(Path(sys.argv[1]).as_uri()+"?mode=ro", uri=True)) as con:
    version = con.execute("pragma user_version").fetchone()[0]
    print("Esquema de producción:", version)
    assert version in (16, 17), "revisar transición desde la versión real"
    with closing(sqlite3.connect(sys.argv[2])) as copia:
        con.backup(copia)
    # Historia que el catálogo no conserva: en v17 las revisiones humanas son versiones de cada dato.
    consultas = {t: f"select count(*) from {t}" for t in ("propuesta_llm", "monitoreo")}
    if version == 16:
        consultas["decision"] = "select count(*) from decision"
    else:
        consultas |= {f"{t} revisadas": f"select count(*) from {t} where etapa = 'revision'"
                      for t in ("metrica", "calificacion", "factor")}
    historia = {nombre: con.execute(sql).fetchone()[0] for nombre, sql in consultas.items()}
    print("Historia:", historia)
    if any(historia.values()):
        sys.exit("Hay historia fuera del catálogo. Conservar la copia y acordar su incorporación antes del corte.")
PY
install -d -o oversaight -g oversaight -m 700 "$s/intercambio"
# El usuario SSH necesita atravesar el padre, pero solo él y root acceden a las copias.
chmod 711 "$s"
install -o oversaight -g oversaight -m 600 "$s/antes/ensayo.sqlite" "$s/intercambio/ensayo.sqlite"
tar -cf "$s/intercambio/corpus.tar" -C "$d/data" corpus
chown oversaight: "$s/intercambio/corpus.tar"
chmod 600 "$s/intercambio/corpus.tar"
```

## 2. Desarrollo y PC antes del merge

**Clon de desarrollo, PowerShell.** Revisá los archivos y armá el commit en la rama de trabajo.
Todo lo que lista `git status` es de esta spec, así que `git add -A` lo toma entero. El mensaje va en un
archivo de texto UTF-8, fuera del repo.
El SHA impreso se usa en ambas computadoras. El push de la rama permite iniciar el CI del PR.

```powershell
$ErrorActionPreference = 'Stop'
function Bien { if ($LASTEXITCODE -ne 0) { throw "Falló el comando anterior ($LASTEXITCODE)" } }
$rama = git branch --show-current; Bien
if (-not $rama -or $rama -eq 'main') { throw 'Elegí la rama de implementación' }
$mensaje = (Resolve-Path (Read-Host 'Archivo con el mensaje de commit')).Path
git status --short; Bien
git add -A; Bien
git diff --cached --stat; Bien
git commit -s -F $mensaje; Bien
if (git status --porcelain) { throw 'Quedaron cambios sin commit' }
$revision = git rev-parse HEAD; Bien
git push -u origin $rama; Bien
$pr = gh pr list --base main --head $rama --state open --json number --jq '.[0].number // empty'; Bien
if (-not $pr) {
    gh pr create --base main --head $rama --title 'Carga inicial y procesamiento diario de informes' --body 'Prepara la carga con GPU y el traspaso a producción. La verificación de la instalación se hará en la VM.'; Bien
    $pr = gh pr view $rama --json number --jq '.number'; Bien
}
"Rama $rama | SHA $revision | PR $pr"
```

**PC con GPU, PowerShell.** Después del commit, copiá el clon de desarrollo entero, con `.git`, a la PC con
GPU, y abrí PowerShell en su raíz. No hace falta GitHub: el bloque comprueba que la copia esté en el SHA
publicado. El worktree comparte los objetos Git y tiene sus propias carpetas de datos, artefactos y corridas.

```powershell
$ErrorActionPreference = 'Stop'
function Bien { if ($LASTEXITCODE -ne 0) { throw "Falló el comando anterior ($LASTEXITCODE)" } }
$vm = 'oversaight@' + (Read-Host 'IP o nombre SSH de la VM')
$OutputEncoding = New-Object Text.UTF8Encoding($false)
$pc = Read-Host 'Ruta de la carga, que todavía no existe: la crea el bloque (ej. E:\carga-09e)'
$gt = (Resolve-Path (Read-Host 'Carpeta con los cuatro gt_*.csv del sistema')).Path
if (Test-Path -LiteralPath $pc) { throw 'Elegí una carpeta nueva' }
if ($pc.StartsWith((Get-Location).Path, [StringComparison]::OrdinalIgnoreCase)) { throw 'La carga va fuera del repo' }
if (git status --porcelain --untracked-files=no) { throw 'La implementación tiene cambios sin commit' }
$revision = Read-Host 'SHA completo publicado desde desarrollo'
if ((git rev-parse HEAD) -ne $revision) { throw 'La copia no está en el SHA publicado' }
git worktree add --detach "$pc" "$revision"; Bien
Set-Location -LiteralPath $pc
$arbol = git rev-parse 'HEAD^{tree}'; Bien
"SHA de la carga: $revision | Árbol: $arbol"
$intercambio = '/srv/oversaight-datos/carga-09e/intercambio'
New-Item -ItemType Directory -Path 'artifacts/transferencia','data' -Force | Out-Null
scp "${vm}:$intercambio/corpus.tar" "${vm}:$intercambio/ensayo.sqlite" artifacts/transferencia/; Bien
tar -xf artifacts/transferencia/corpus.tar -C data; Bien
$destinoGT = New-Item -ItemType Directory -Force data/sistema/ground_truth
'gt_informes','gt_observaciones','gt_ratings','gt_factores' | ForEach-Object {
    Copy-Item -LiteralPath (Join-Path $gt "$_.csv") -Destination $destinoGT
}
$env:OVERSAIGHT_DATA_DIR = Join-Path $pc 'data/corpus/pdf'
$env:OVERSAIGHT_RUNS_DIR = Join-Path $pc 'artifacts/transferencia/runs-ensayo'
$env:OVERSAIGHT_BASE = Join-Path $pc 'artifacts/transferencia/ensayo.sqlite'
$env:OVERSAIGHT_ENTORNO = 'desarrollo'
Remove-Item Env:OVERSAIGHT_COMMIT -ErrorAction SilentlyContinue
uv run --all-packages --extra cuda python -c "import torch; assert torch.cuda.is_available(), 'CUDA no disponible'; print(torch.cuda.get_device_name())"; Bien
uv run --no-sync python -c "from oversaight import base; c=base.escritura(); print('Esquema ensayo:',base.migrar(c)); c.close()"; Bien
@'
from contextlib import closing
from oversaight import base
with closing(base.lectura()) as con:
    assert base.version(con) == 19 and con.execute("pragma quick_check").fetchone()[0] == "ok"
    assert con.execute("pragma foreign_key_check").fetchone() is None
    sql = "select split, count(*), count(extraccion_id), count(completado_id) from catalogo group by split"
    for fila in con.execute(sql):
        print(*fila)
'@ | uv run --no-sync python -; Bien
```

El ensayo migra la copia de producción a v19 sin llamar al LLM. Tiene que imprimir `Esquema ensayo: 19` y una
fila por partición: informes, extraídos y completados. La copia conserva el catálogo previo a la
reclasificación del §1; la base nueva se arma con el CSV reclasificado. Conservá `ensayo.sqlite.antes-v<N>`.

**Clon de desarrollo, misma sesión del PR.** Con el ensayo aprobado, esperá los checks del PR. Si GitHub
todavía no los registró, repetí `gh pr checks` cuando figuren. La PC puede empezar el punto 3 en paralelo.
Durante el traspaso reservá main para ese árbol de fuentes. La VM verificará su identidad antes de instalar.

```powershell
gh pr checks $pr --watch; Bien
gh pr merge $pr --merge --match-head-commit $revision; Bien
git fetch origin main; Bien
git diff --name-only $revision origin/main; Bien
```

## 3. PC con GPU

Los presupuestos del servidor son por corrida. La carga local usa `--sin-tope` en ambas etapas. El bloque
imprime una estimación orientativa antes de usar GPU. Toma USD 0,0039 por informe de FIX y Moody’s para
métricas y atributos, y USD 0,0019 para factores. El monitoreo se contabiliza aparte y depende de las bajas
detectadas. [Piloto de completado](../reports/experimentos/exp-004b_completado-llm/README.md) ·
[Piloto de factores](../reports/experimentos/exp-005_factores/README.md)

```powershell
if (-not $env:OPENROUTER_API_KEY) {
    $clave = Get-Credential -UserName 'OpenRouter' -Message 'Pegá la clave en el campo contraseña'
    $env:OPENROUTER_API_KEY = $clave.GetNetworkCredential().Password
    Remove-Variable clave
}
$env:OVERSAIGHT_ENTORNO = 'produccion'
$env:OVERSAIGHT_BASE = Join-Path $pc 'artifacts/base/inicial.sqlite'
$env:OVERSAIGHT_RUNS_DIR = Join-Path $pc 'runs'
if (Test-Path -LiteralPath $env:OVERSAIGHT_BASE) { throw 'La base existe. Retomá por la etapa pendiente.' }
uv run --no-sync oversaight cargar --catalogo; Bien
@'
from hashlib import file_digest
from pathlib import Path
import csv
from oversaight import perfiles
with Path("data/corpus/manifest.csv").open(encoding="utf-8-sig", newline="") as f:
    filas = list(csv.DictReader(f))
for fila in filas:
    with (Path("data/corpus/pdf") / fila["file_name"]).open("rb") as pdf:
        assert file_digest(pdf, "sha256").hexdigest() == fila["sha256"], "PDF distinto del catálogo"
print("PDF verificados:", len(filas))
agencias = {nombre for p in perfiles.cargar() for nombre in (p.nombre, p.agencia)}
cantidad = sum(f["agency"] in agencias for f in filas)
print(f"Informes con perfil: {cantidad}. Estimacion de completado: USD {cantidad * (0.0039 + 0.0019):.2f}")
'@ | uv run --no-sync python -; Bien
uv run --no-sync oversaight ingestar --all --force; Bien
uv run --no-sync oversaight extraer --all; Bien
uv run --no-sync oversaight completar --all --sin-tope; Bien
uv run --no-sync oversaight monitorear --all --sin-tope; Bien
```

Si una etapa falla, corregí la causa y repetila con la misma base. Para continuar ingesta, usá
`uv run --no-sync oversaight ingestar --all`; extraer y monitorear saltean lo terminado. Si una escritura de
monitoreo falló después de generar su JSON, recuperalo con el `oversaight cargar --run` indicado en consola
antes de reintentar. Conservá las trazas MLflow en esta PC; la interfaz de la VM lee SQLite y los JSON.
Si el control de cobertura encuentra completados pendientes, corregí el fallo y volvé a ejecutar
`uv run --no-sync oversaight completar --all --sin-tope`. Reutiliza las respuestas guardadas y deja una
corrida con predicción de todos los informes para evaluar. Luego repetí el monitoreo y los controles.

## 4. Clon de desarrollo, controles y transferencia

La carga (`8d187f9`) se pasó de la PC con GPU al clon de desarrollo: `artifacts/base/inicial.sqlite`,
`artifacts/ingesta`, `runs/` y `data/` (corpus y `data/sistema/ground_truth`). Lo que se despliega es main,
con la web de 09f y sus arreglos. Corré este bloque en la raíz del clon cuando el PR de la rama ya esté en main
con CI verde: exige que el árbol del clon sea el de `origin/main`, y lo escribe en `arbol` para el control de §5.
Evaluá la corrida completa de completado con el ground truth de dev. Los conteos por partición tienen que
coincidir con el catálogo exportado, con cero extracciones, completados o monitoreos pendientes. Las corridas
viejas de `runs/archive` no viajan. El bloque deja la ventana apuntando a la base de la carga en modo
producción: al terminar, cerrala antes de seguir trabajando en el clon.

```powershell
$ErrorActionPreference = 'Stop'
function Bien { if ($LASTEXITCODE -ne 0) { throw "Falló el comando anterior ($LASTEXITCODE)" } }
$vm = 'oversaight@' + (Read-Host 'IP o nombre SSH de la VM')
$OutputEncoding = New-Object Text.UTF8Encoding($false)
$pc = (Get-Location).Path
$intercambio = '/srv/oversaight-datos/carga-09e/intercambio'
git fetch origin main; Bien
if (git status --porcelain --untracked-files=no) { throw 'El clon tiene cambios sin commit' }
$arbol = git rev-parse 'HEAD^{tree}'; Bien
if ((git rev-parse 'origin/main^{tree}') -ne $arbol) { throw 'El clon no tiene el árbol de origin/main: actualizalo' }
"Árbol a desplegar: $arbol"
$env:OVERSAIGHT_ENTORNO = 'produccion'
$env:OVERSAIGHT_BASE = Join-Path $pc 'artifacts/base/inicial.sqlite'
$env:OVERSAIGHT_RUNS_DIR = Join-Path $pc 'runs'
$env:OVERSAIGHT_DATA_DIR = Join-Path $pc 'data/corpus/pdf'
Remove-Item Env:OVERSAIGHT_COMMIT -ErrorAction SilentlyContinue
# Por nombre (empieza con la fecha): la copia entre computadoras cambia la fecha de las carpetas.
$ult = (Get-ChildItem $env:OVERSAIGHT_RUNS_DIR -Directory -Filter '*-completado-*' |
        Sort-Object Name | Select-Object -Last 1).Name
Get-ChildItem "$env:OVERSAIGHT_RUNS_DIR/*/meta.json" | ForEach-Object {
    $m = Get-Content -LiteralPath $_.FullName -Raw -Encoding utf8 | ConvertFrom-Json
    if ($m.PSObject.Properties['tope_usd']) {
        [pscustomobject]@{ corrida = $_.Directory.Name; tope_usd = $m.tope_usd; costo_usd = $m.costo_usd } | ConvertTo-Json -Compress
    }
}
uv run --no-sync oversaight evaluar --run $ult --split dev; Bien
@'
from collections import Counter
from contextlib import closing
from pathlib import Path
import csv
import json
from oversaight import base, ingesta, registro
with Path("data/corpus/manifest.csv").open(encoding="utf-8-sig", newline="") as f:
    catalogo = list(csv.DictReader(f))
esperado = Counter(r["split"] for r in catalogo)
config = ingesta.hash_config(ingesta.cargar_config())
dispositivos = Counter()
for r in catalogo:
    ruta = ingesta.carpeta(r["doc_id"], config) / "manifest.json"
    m = json.loads(ruta.read_text(encoding="utf-8"))
    assert (m["sha256"], m["config_hash"]) == (r["sha256"], config)
    dispositivos[m["dispositivo"]] += 1
print("Dispositivos de ingesta:", dict(dispositivos))
assert all(d.startswith("cuda") for d in dispositivos)
with closing(base.lectura()) as con:
    assert base.version(con) == 19 and con.execute("pragma quick_check").fetchone()[0] == "ok"
    assert con.execute("pragma foreign_key_check").fetchone() is None
    sql = """select split,count(*),count(extraccion_id),sum(completado_id=extraccion_id),
             sum(exists(select 1 from monitoreo m where m.doc_id=c.doc_id and m.extraccion_id=c.extraccion_id))
             from catalogo c group by split"""
    filas = list(con.execute(sql))
    assert dict((r[0], r[1]) for r in filas) == esperado and esperado["holdout"] == 39
    for split, n, extraidos, completados, monitoreados in filas:
        print(split, n, extraidos, completados, monitoreados)
        assert (n, n, n) == (extraidos, completados, monitoreados)
    # Cada tarea vuelve a detectar los ya monitoreados: si una revisión cambia el resultado, se monitorean.
    print("Motivos:", dict(con.execute("select motivo,count(*) from v_ultimo_monitoreo group by motivo")))
    assert not con.execute("select 1 from ejecucion where fin is null").fetchone()
ultimas = {}
for r in registro.corridas(100000):
    ultimas.setdefault(r["comando"], r)
for nombre in ("ingesta", "extraccion", "completado", "monitoreo"):
    r = ultimas[nombre]
    print(r["run_id"], r["estado"], r["errores"])
    assert r["estado"] == "completa" and r["errores"] == 0
'@ | uv run --no-sync python -; Bien
$env:OVERSAIGHT_RESPALDOS = Join-Path $pc 'artifacts/transferencia/respaldo'
if (Test-Path "$env:OVERSAIGHT_RESPALDOS/oversaight-inicial.sqlite") { throw 'La copia de entrega ya existe; comprobá su procedencia antes de reutilizarla.' }
uv run --no-sync oversaight respaldar --inicial; Bien
Set-Content -LiteralPath artifacts/transferencia/arbol -Encoding ascii -Value $arbol
tar -cf artifacts/transferencia/carga.tar --exclude runs/archive artifacts/ingesta runs -C artifacts/transferencia/respaldo oversaight-inicial.sqlite; Bien
$hash = (Get-FileHash artifacts/transferencia/carga.tar -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath artifacts/transferencia/SHA256 -Encoding ascii -Value "$hash  carga.tar"
scp artifacts/transferencia/carga.tar artifacts/transferencia/SHA256 artifacts/transferencia/arbol "${vm}:$intercambio/"; Bien
```

## 5. VM, instalación con la web parada

Guardá el bloque en un archivo y correlo con `sudo bash`. Esperá CI verde en main. Si el árbol cambió por otra modificación de código, revisá
esa diferencia antes del corte. Los cambios exclusivos a documentación humana listada abajo permiten reutilizar
la carga. Hasta terminar la verificación web, mantené congeladas las revisiones. El comando
de despliegue reconstruye la imagen y aplica el catálogo. Verificá el SHA servido incluso si el script sale con cero.

```bash
set -euo pipefail
cd /srv/oversaight
d=/srv/oversaight-datos
s=$d/carga-09e
g() { sudo -Hu oversaight git -C /srv/oversaight "$@"; }
g fetch origin main
nuevo=$(g rev-parse origin/main)
arbol=$(tr -d '\r\n' < "$s/intercambio/arbol")
if [[ $(g rev-parse 'origin/main^{tree}') != "$arbol" ]]; then
  diferencias=$(g diff --name-only "$arbol" 'origin/main^{tree}')
  printf '%s\n' "$diferencias"
  while IFS= read -r archivo; do
    case "$archivo" in README.md|AGENTS.md|ARCHITECTURE.md|SPECS.md|DISTANCIA.md|CHANGELOG.md|deploy/*.md|specs/*.md|docs/*.md) ;;
      *) echo "Cambió un archivo ajeno a la documentación operativa: revisar $archivo"; exit 1 ;;
    esac
  done <<< "$diferencias"
fi
ci=$(sudo -Hu oversaight gh run list --branch main --event push --workflow CI --limit 20 --json headSha,conclusion |
     jq -r --arg sha "$nuevo" 'map(select(.headSha==$sha))[0].conclusion // empty')
test "$ci" = success
(cd "$s/intercambio"; tr -d '\r' < SHA256 | sha256sum -c -)
mkdir "$s/nueva"
tar -xf "$s/intercambio/carga.tar" -C "$s/nueva"
python3 - "$s/nueva/oversaight-inicial.sqlite" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).as_uri()+"?mode=ro", uri=True) as con:
    assert con.execute("pragma user_version").fetchone() == (19,)
    assert con.execute("pragma quick_check").fetchall() == [("ok",)]
    assert con.execute("pragma foreign_key_check").fetchone() is None
    print("Paquete válido, informes:", con.execute("select count(*) from catalogo").fetchone()[0])
PY
# Impide colisiones con corridas ya publicadas.
for run in "$s/nueva/runs"/*; do test ! -e "$d/runs/${run##*/}"; done
find "$s/nueva/runs" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' > "$s/corridas-entrega"
g checkout --detach "$nuevo"
cp deploy/oversaight-*.service deploy/oversaight-*.timer /etc/systemd/system/
systemctl daemon-reload
# Actualizar únicamente las rutas de esta instalación. La clave existente nunca sale por consola.
sed -i '/^OVERSAIGHT_BASE_PRUEBAS=/d; /^OVERSAIGHT_RESPALDOS=/d' .env
printf '\nOVERSAIGHT_BASE_PRUEBAS=/app/artifacts/base/pruebas.sqlite\nOVERSAIGHT_RESPALDOS=%s/respaldos\n' "$d" >> .env
chmod 600 .env
if ! docker compose run --rm --no-deps --entrypoint sh tareas -c 'test -n "$OPENROUTER_API_KEY"'; then
  read -rsp 'Clave de OpenRouter: ' clave; echo
  test -n "$clave"
  sed -i '/^OPENROUTER_API_KEY=/d' .env
  printf '\nOPENROUTER_API_KEY=%s\n' "$clave" >> .env
  unset clave
fi
# Apartar también Testing, los diarios SQLite, .cierres, antes-v y respaldos de la generación anterior.
# La imagen nueva y la anterior permanecen referenciadas por etiquetas Docker distintas.
for carpeta in artifacts/base artifacts/ingesta respaldos; do
  mkdir -p "$s/antes/$(dirname "$carpeta")"
  if [[ -d "$d/$carpeta" ]]; then mv -T "$d/$carpeta" "$s/antes/$carpeta"; else touch "$s/antes/${carpeta##*/}.ausente"; fi
done
install -d -o oversaight -g oversaight "$d/artifacts/base" "$d/respaldos"
install -m 600 "$s/nueva/oversaight-inicial.sqlite" "$d/artifacts/base/oversaight.sqlite"
mv -T "$s/nueva/artifacts/ingesta" "$d/artifacts/ingesta"
mv "$s/nueva/runs/"* "$d/runs/"
sudo -Hu oversaight bash deploy/desplegar.sh --reintentar
jq -e --arg sha "$nuevo" '.commit==$sha and .estado=="desplegado"' "$d/runs/despliegue.json"
test "$(docker compose exec -T ui cat /app/COMMIT_IMAGEN)" = "$nuevo"
test "$(docker compose run --rm --no-deps tareas cat /app/COMMIT_IMAGEN)" = "$nuevo"
docker compose ps
docker compose run --rm --no-deps tareas oversaight respaldar --inicial
docker compose run --rm --no-deps tareas oversaight respaldar --pruebas
python3 - "$d" <<'PY'
from contextlib import closing
from pathlib import Path
import sqlite3, sys
d = Path(sys.argv[1])
rutas = ["artifacts/base/oversaight.sqlite", "respaldos/oversaight-inicial.sqlite", "artifacts/base/pruebas.sqlite"]
contar = "select (select count(*) from catalogo),(select count(*) from propuesta_llm),(select count(*) from monitoreo),(select count(*) from v_alerta)"
previa = None
for ruta in rutas:
    with closing(sqlite3.connect((d / ruta).as_uri()+"?mode=ro", uri=True)) as con:
        assert con.execute("pragma user_version").fetchone() == (19,)
        assert con.execute("pragma quick_check").fetchall() == [("ok",)]
        conteos = con.execute(contar).fetchone()
        assert previa in (None, conteos)
        print(ruta, "v19", conteos)
        previa = conteos
PY
```

Abrí la web. El ingreso propone Testing: elegí **Producción** y, en la página Estado, comprobá el SHA del
despliegue, la versión 19 y los informes. Recorré la bandeja y las alertas. Salí, entrá con **Testing** y
comprobá que el total de informes baja en los 39 del holdout, aunque ambas copias contienen todas las filas.
Anotá el resultado antes de habilitar el procesamiento.

## 6. VM, primer ciclo y cierre

Este bloque deja todo funcionando:
- la web y el túnel;
- el deploy, que se revisa cada 5 minutos;
- el respaldo diario;
- la tarea diaria de las 3:00, que hace en orden la descarga de la CNV (`oversaight descargar`), la ingesta,
  la extracción, el completado y el monitoreo de lo nuevo y lo pendiente.

Habilita los tres timers, corre en el momento el primer ciclo completo y comprueba que cada etapa haya
dejado su corrida `completa`. Se puede repetir tal cual: por ejemplo, para retomar después de pausar la tarea
diaria (`systemctl disable --now oversaight-tareas.timer`). Solo revisa las corridas del ciclo nuevo. Para la CNV, informa cuántas presentaciones vio y cuántas guardó. Al final
exige que los timers estén habilitados y activos, y que `ui` y `cloudflared` estén corriendo.

```bash
set -euo pipefail
cd /srv/oversaight
d=/srv/oversaight-datos
sha=$(sudo -Hu oversaight git rev-parse HEAD)
jq -e --arg sha "$sha" '.estado=="desplegado" and .commit==$sha' "$d/runs/despliegue.json"
inicio_fichero=$(mktemp "$d/carga-09e/ciclo.XXXXXX")
inicio=$(date -Iseconds)
systemctl enable --now oversaight-deploy.timer oversaight-respaldo.timer oversaight-tareas.timer
systemctl list-timers --all 'oversaight-*'
# Persistent=true puede disparar una corrida inmediatamente si se perdió el horario.
# Si todavía no empezó ninguna desde la activación, ejecutá ahora la primera.
ultimo=$(systemctl show -p ExecMainStartTimestamp --value oversaight-tareas.service)
if [[ -z "$ultimo" || $(date -d "$ultimo" +%s) -lt $(date -d "$inicio" +%s) ]]; then
  systemctl start oversaight-tareas.service
fi
while [[ $(systemctl show -p ActiveState --value oversaight-tareas.service) == @(activating|active) ]]; do sleep 2; done
systemctl show -p Result -p ExecMainStatus -p ExecMainStartTimestamp -p ExecMainExitTimestamp oversaight-tareas.service
test "$(systemctl show -p Result --value oversaight-tareas.service)" = success
jq -e --arg sha "$sha" '.estado=="desplegado" and .commit==$sha' "$d/runs/despliegue.json"
for etapa in descarga ingesta extraccion completado monitoreo; do
  run=$(find "$d/runs" -mindepth 1 -maxdepth 1 -type d -name "*-$etapa-*" -newer "$inicio_fichero" | sort | tail -1)
  test -n "$run"
  echo "${run##*/}"
  tail -1 "$run/eventos.jsonl" | jq -e '.etapa=="corrida" and .estado=="completa"'
  case "$etapa" in
    descarga) jq -s 'map(select(.etapa=="descarga" and .evento=="fin")) |
                     {vistas: length, guardadas: map(select(.archivo != null)) | length}' "$run/eventos.jsonl" ;;
    completado) jq '{run_id,tope_usd,costo_usd}' "$run/meta.json" ;;
    monitoreo) jq '{run_id,tope_usd,costo_usd,terminados,esperando_antecedentes:(.esperando_antecedentes|length)}' "$run/meta.json" ;;
  esac
done
# Queda todo levantado: los timers habilitados (también tras un reinicio) y en espera, y la web con su túnel.
for nombre in deploy respaldo tareas; do
  test "$(systemctl is-enabled "oversaight-$nombre.timer")" = enabled
  test "$(systemctl is-active "oversaight-$nombre.timer")" = active
done
systemctl list-timers --all 'oversaight-*'
corriendo=$(docker compose ps --status running --services)
grep -qx ui <<< "$corriendo"
grep -qx cloudflared <<< "$corriendo"
echo "Todo levantado: web, túnel, deploy, respaldo y tarea diaria con descarga de la CNV."
```

Devolvé el SHA de la carga y del deploy, los conteos por partición y etapa, los motivos del monitoreo, los identificadores de corridas,
el tope y gasto de sus `meta.json`, las presentaciones de la CNV vistas y guardadas, los tres controles v19,
el control web y la salida de estado y timers.
Compartí resúmenes agregados. Conservá localmente los PDF, los JSON por informe, las trazas y las claves.
Para diagnosticar un error en la VM, consultá `journalctl -u oversaight-tareas.service --since "$inicio"`.
La spec queda pendiente hasta verificar estas salidas.

## 7. VM, emisores con el nombre de la calificadora

La regla de Moody's tomaba como emisor la sociedad de la nota de portada («… Agente de Calificación de Riesgo
S.A., Registro No.3»). El fix de la regla no cambia lo ya guardado, porque el deploy no reextrae. Este bloque
corrige solo la tabla `emisor` con la lista revisada `emisores-nombres.csv` (`cuit,nombre`), armada en el clon
con el título de portada de los informes. Corré el bloque después de desplegar el fix de la regla.

Desde la raíz del clon, en la PC:

```powershell
scp artifacts/transferencia/emisores-nombres.csv "oversaight@<VM>:/srv/oversaight-datos/carga-09e/intercambio/"
```

En la VM, guardá el bloque en un archivo y correlo con `sudo bash`. Respalda, corrige solo los emisores que
siguen con el nombre de la calificadora y no tienen una corrección humana, y regenera Testing desde la base
corregida. Marca `nombre_corregido = 1`, como una corrección humana, para que una reextracción no lo pise.
Repetirlo no cambia nada.

```bash
set -euo pipefail
cd /srv/oversaight
s=/srv/oversaight-datos/carga-09e
docker compose run --rm --no-deps tareas oversaight respaldar
docker compose run --rm --no-deps -T -v "$s/intercambio/emisores-nombres.csv:/tmp/emisores.csv:ro" \
  tareas uv run --no-sync python - /tmp/emisores.csv <<'PY'
import csv
import sys
from contextlib import closing

from oversaight import base

with open(sys.argv[1], encoding="utf-8", newline="") as archivo:
    filas = list(csv.DictReader(archivo))
with closing(base.escritura()) as conexion:
    conexion.execute("BEGIN IMMEDIATE")
    corregidos = sum(conexion.execute(
        "UPDATE emisor SET nombre = ?, nombre_corregido = 1 WHERE cuit = ? AND nombre_corregido = 0 "
        "AND nombre LIKE '%Calificación de Riesgo%'", (fila["nombre"], fila["cuit"])).rowcount for fila in filas)
    conexion.execute("COMMIT")
    quedan = conexion.execute("SELECT cuit FROM emisor WHERE nombre LIKE '%Calificación de Riesgo%'").fetchall()
print(f"{corregidos} de {len(filas)} emisores corregidos; siguen con el nombre de la calificadora: "
      f"{[fila[0] for fila in quedan]}")
PY
docker compose run --rm --no-deps tareas oversaight respaldar --pruebas
```

Se espera «46 de 46» y, como pendientes, solo `33711316839` y `30708329122`, cuyo catálogo mezcla informes de
varios emisores (`docs/abierto.md`). Vuelta atrás: restaurar el respaldo de la primera línea según
[`README.md`](README.md).

## Vuelta atrás durante el corte

Si falla el primer bloque antes de guardar la imagen y el commit antiguos, recuperá la web directamente
desde el clon anterior con `cd /srv/oversaight` y `docker compose up -d --no-deps --no-build ui cloudflared`.
Los timers deben seguir apagados mientras main tenga un despliegue pendiente. Si ya hay una imagen etiquetada
y el commit, el entorno y el registro en `antes/`, la base vieja sigue disponible. Si empezó el intercambio,
el siguiente bloque recupera lo apartado, incluso tras un intercambio parcial. Sirve **antes de reabrir
revisiones o procesar informes nuevos**. Si ya hubo escrituras nuevas, conservá ambas generaciones y resolvé
su incorporación antes de volver a servir la vieja.

```bash
set -euo pipefail
cd /srv/oversaight
d=/srv/oversaight-datos
s=$d/carga-09e
for nombre in deploy tareas respaldo; do
  if systemctl cat "oversaight-$nombre.timer" >/dev/null 2>&1; then
    systemctl disable --now "oversaight-$nombre.timer"
    while [[ $(systemctl show -p ActiveState --value "oversaight-$nombre.service") != @(inactive|failed) ]]; do sleep 2; done
  fi
done
docker compose stop cloudflared ui
fallida=$(mktemp -d "$s/fallida.XXXXXX")
for carpeta in artifacts/base artifacts/ingesta respaldos; do
  if [[ -e "$s/antes/$carpeta" || -e "$s/antes/${carpeta##*/}.ausente" ]]; then
    mkdir -p "$fallida/$(dirname "$carpeta")"
    if [[ -e "$d/$carpeta" ]]; then mv -T "$d/$carpeta" "$fallida/$carpeta"; fi
    if [[ -e "$s/antes/$carpeta" ]]; then mv -T "$s/antes/$carpeta" "$d/$carpeta"; fi
  fi
done
if [[ -f "$s/corridas-entrega" ]]; then
  mkdir "$fallida/runs"
  while IFS= read -r nombre; do
    if [[ -d "$d/runs/$nombre" ]]; then mv -T "$d/runs/$nombre" "$fallida/runs/$nombre"; fi
  done < "$s/corridas-entrega"
  mv "$s/corridas-entrega" "$fallida/"
fi
if [[ -d "$s/nueva" ]]; then mv -T "$s/nueva" "$fallida/entrega"; fi
cp -p "$d/runs/despliegue.json" "$fallida/despliegue.json"
cp -p "$s/antes/despliegue.json" "$d/runs/despliegue.json"
cp -p "$s/antes/env" .env
mkdir "$fallida/unidades"
for unidad in /etc/systemd/system/oversaight-{deploy,tareas,respaldo}.{service,timer}; do
  if [[ -e "$unidad" || -L "$unidad" ]]; then mv "$unidad" "$fallida/unidades/"; fi
done
cp -a "$s/antes/unidades/." /etc/systemd/system/
systemctl daemon-reload
sudo -Hu oversaight git checkout --detach "$(cat "$s/antes/commit")"
docker image tag oversaight-ui:antes-09e oversaight-ui
docker compose up -d --no-deps --no-build --force-recreate ui cloudflared
docker compose ps
```

La web vuelve a servir la base antigua con su propia imagen. Los timers quedan detenidos hasta que se corrija
el fallo. Para reintentar con la misma entrega y el catálogo aún congelado, detené otra vez las escrituras
con `docker compose stop cloudflared ui` y repetí desde el punto 5. Si hubo nuevas revisiones o descargas,
reconciliá esas escrituras antes de reutilizar el paquete. El clon limpio puede quedar en el commit anterior con HEAD
separado; el próximo despliegue explícito vuelve a seleccionar el commit aprobado.
