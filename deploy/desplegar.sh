#!/usr/bin/env bash
# Lleva el servidor a origin/main si el CI de ese commit pasó y reconstruye la interfaz. Actualiza el código,
# nunca los datos: el servicio `catalogo` aplica las migraciones pendientes (antes copia la base, `base.migrar`)
# y nada se vuelve a procesar; reprocesar un informe es una acción a mano (deploy/README.md). El registro queda en
# ${OVERSAIGHT_DATOS}/runs/despliegue.json, que lee la interfaz. Lo corre oversaight-deploy.timer cada 5 minutos.
# Los datos están fuera del clon: `reset --hard` no los toca.
set -euo pipefail
cd "$(dirname "$0")/.."

datos=$(sed -n 's/^OVERSAIGHT_DATOS=//p' .env | tail -n 1)
[ -n "$datos" ] || { echo "falta OVERSAIGHT_DATOS en .env" >&2; exit 1; }
registro="$datos/runs/despliegue.json"

# En fila: dos deploys no corren a la vez; el segundo espera al primero.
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

# escribir_registro <commit> <desplegado_en>: temporal y `mv`, atómico.
escribir_registro() {
  local tmp
  tmp=$(mktemp "$registro.XXXXXX")
  jq -n --arg commit "$1" --arg titulo "$(titulo "$1")" \
    --arg fecha_commit "$(git log -1 --format=%cI "$1")" --arg desplegado_en "$2" '
    {rama: "main", commit: $commit, titulo: $titulo, fecha_commit: $fecha_commit,
     desplegado_en: $desplegado_en}' > "$tmp"
  chmod 644 "$tmp"   # mktemp lo crea 600: que la interfaz lo lea aunque no corra como root
  mv -f "$tmp" "$registro"
}

[ $# -eq 0 ] || { echo "uso: desplegar.sh" >&2; exit 2; }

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

git reset --hard --quiet "$nuevo"
# Antes de arrancar la interfaz, Compose espera al servicio catalogo: carga los CSV si es la primera
# vez, copia la base si hay migraciones pendientes y las aplica. Un fallo (también de la copia) deja el commit
# sin registrar para que el timer lo reintente.
OVERSAIGHT_COMMIT="$nuevo" docker compose up -d --build --remove-orphans ui cloudflared
docker image prune -f
escribir_registro "$nuevo" "$(ahora)"
echo "Desplegado ${nuevo:0:7}"
