#!/usr/bin/env bash
# Lleva el servidor a origin/main si el CI de ese commit pasó, reconstruye la interfaz y deja la base al día:
# si el diff desde la última base al día toca deploy/rutas-extraccion.txt, reextrae; si toca
# deploy/rutas-ingesta.txt, no reextrae y marca `falta_ingestar` (la ingesta la corre la persona). El estado queda
# en ${OVERSAIGHT_DATOS}/runs/despliegue.json, que lee la interfaz. Lo corre oversaight-deploy.timer cada 5
# minutos; `desplegar.sh reextraer` corre solo la reextracción sobre el commit desplegado (deploy/README.md).
# Los datos están fuera del clon: `reset --hard` no los toca.
set -euo pipefail
cd "$(dirname "$0")/.."

datos=$(sed -n 's/^OVERSAIGHT_DATOS=//p' .env | tail -n 1)
[ -n "$datos" ] || { echo "falta OVERSAIGHT_DATOS en .env" >&2; exit 1; }
registro="$datos/runs/despliegue.json"

# En fila: el deploy del timer y un `reextraer` a mano no corren a la vez; el segundo espera al primero.
exec 9>"$datos/runs/.desplegar.lock"
flock 9

ahora() { date -Iseconds; }

# Un campo del registro, vacío si no hay registro o el campo es null.
campo() { if [ -f "$registro" ]; then jq -r "$1 // empty" "$registro"; fi; }

# titulo <commit>: el asunto del commit; en un merge («Merge pull request #N from …»), la primera línea del
# cuerpo, que en GitHub es el título del PR.
titulo() {
  local cuerpo=""
  if git rev-parse --verify --quiet "$1^2" > /dev/null; then
    cuerpo=$(git log -1 --format=%b "$1")
    cuerpo=${cuerpo%%$'\n'*}
  fi
  if [ -n "$cuerpo" ]; then echo "$cuerpo"; else git log -1 --format=%s "$1"; fi
}

# escribir_registro <commit> <desplegado_en> <commit_base> <estado> <inicio> <fin>: temporal y `mv`, atómico.
escribir_registro() {
  local tmp
  tmp=$(mktemp "$registro.XXXXXX")
  jq -n --arg commit "$1" --arg titulo "$(titulo "$1")" \
    --arg fecha_commit "$(git log -1 --format=%cI "$1")" --arg desplegado_en "$2" --arg commit_base "$3" \
    --arg estado "$4" --arg inicio "$5" --arg fin "$6" '
    def nulo: if . == "" then null else . end;
    {rama: "main", commit: $commit, titulo: $titulo, fecha_commit: $fecha_commit, desplegado_en: $desplegado_en,
     commit_base: ($commit_base | nulo),
     reextraccion: {estado: $estado, inicio: ($inicio | nulo), fin: ($fin | nulo)}}' > "$tmp"
  chmod 644 "$tmp"   # mktemp lo crea 600: que la interfaz lo lea aunque no corra como root
  mv -f "$tmp" "$registro"
}

# toca <lista>: ¿algún archivo de $cambios empieza con un prefijo de deploy/<lista>?
toca() {
  awk 'NR == FNR { sub(/\r$/, ""); if (NF) prefijos[++n] = $0; next }
       { for (i = 1; i <= n; i++) if (index($0, prefijos[i]) == 1) { hallado = 1; exit } }
       END { exit !hallado }' "deploy/$1" <(printf '%s\n' "$cambios")
}

# reextraer <commit> <desplegado_en> <commit_base>: `ok` adelanta commit_base al commit; `fallida` no.
reextraer() {
  local inicio
  inicio=$(ahora)
  escribir_registro "$1" "$2" "$3" en_curso "$inicio" ""
  if docker compose run --rm tareas oversaight extraer --all --force; then
    escribir_registro "$1" "$2" "$1" ok "$inicio" "$(ahora)"
    echo "Reextraída la base con ${1:0:7}"
  else
    escribir_registro "$1" "$2" "$3" fallida "$inicio" "$(ahora)"
    echo "Reextracción fallida con ${1:0:7}: corré deploy/desplegar.sh reextraer" >&2
    return 1
  fi
}

case "${1:-}" in
  "") ;;
  reextraer)
    [ -f "$registro" ] || { echo "sin $registro: no hay deploy registrado" >&2; exit 1; }
    reextraer "$(campo .commit)" "$(campo .desplegado_en)" "$(campo .commit_base)"
    exit ;;
  *) echo "uso: desplegar.sh [reextraer]" >&2; exit 2 ;;
esac

git fetch --quiet origin main
nuevo=$(git rev-parse origin/main)
# Contra el registro, no contra HEAD: un build que falló después del `reset --hard` se reintenta, y sin registro
# (el primer deploy con este script) se despliega igual para escribirlo.
[ "$(campo .commit)" = "$nuevo" ] && exit 0

conclusion=$(gh run list --branch main --event push --workflow CI --limit 20 --json headSha,conclusion \
  --jq "map(select(.headSha == \"$nuevo\"))[0].conclusion // \"\"")
if [ "$conclusion" != "success" ]; then
  echo "origin/main ${nuevo:0:7}: CI «${conclusion:-sin terminar}», no se despliega"
  exit 0
fi

# El diff sale del último commit con la base al día: lo que quedó sin reextraer o sin ingerir se vuelve a ver.
base=$(campo .commit_base)
base=${base:-$(git rev-parse HEAD)}
git reset --hard --quiet "$nuevo"
# Antes de arrancar la interfaz, Compose espera al servicio catalogo: carga los CSV si es la primera
# vez y termina las migraciones. Un fallo deja el commit sin registrar para que el timer lo reintente.
docker compose up -d --build --remove-orphans ui cloudflared
docker image prune -f
desplegado_en=$(ahora)
echo "Desplegado ${nuevo:0:7}"

if ! git cat-file -e "$base^{commit}" 2>/dev/null; then
  echo "commit_base ${base:0:7} no está en git: se reextrae"
  reextraer "$nuevo" "$desplegado_en" "$base"   # sigue sin estar en git: el deploy siguiente reextrae de nuevo
  exit
fi
cambios=$(git diff --name-only --no-renames "$base" "$nuevo")
if toca rutas-ingesta.txt; then
  escribir_registro "$nuevo" "$desplegado_en" "$base" falta_ingestar "" ""
  echo "El diff toca la ingesta: falta ingestar (ingestar --all y después desplegar.sh reextraer)"
elif toca rutas-extraccion.txt; then
  reextraer "$nuevo" "$desplegado_en" "$base"
else
  escribir_registro "$nuevo" "$desplegado_en" "$nuevo" no_hace_falta "" ""
fi
