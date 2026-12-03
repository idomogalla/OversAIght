#!/usr/bin/env bash
# Lleva el servidor a origin/main si el CI de ese commit pasó y reconstruye la interfaz. Actualiza el código,
# nunca los datos: el servicio `catalogo` aplica las migraciones pendientes (antes copia la base, `base.migrar`)
# y nada se vuelve a procesar; reprocesar un informe es una acción a mano (deploy/README.md). El registro queda en
# ${OVERSAIGHT_DATOS}/runs/despliegue.json, que lee la interfaz. Lo corre oversaight-deploy.timer cada 5 minutos.
# Los datos están fuera del clon: `reset --hard` no los toca.
set -euo pipefail
cd "$(dirname "$0")/.."

source deploy/con-bloqueo.sh
registro="$datos/runs/despliegue.json"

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

# escribir_registro <commit> <desplegado_en> <estado> [<paso>]: temporal y `mv`, atómico. `paso` dice dónde
# falló: imagen, migracion o web. En «web» la base ya quedó migrada y sigue sirviendo la web anterior.
escribir_registro() {
  local tmp
  tmp=$(mktemp "$registro.XXXXXX")
  jq -n --arg commit "$1" --arg titulo "$(titulo "$1")" \
    --arg fecha_commit "$(git log -1 --format=%cI "$1")" --arg desplegado_en "$2" --arg estado "$3" \
    --arg paso "${4:-}" '
    {estado: $estado, rama: "main", commit: $commit, titulo: $titulo, fecha_commit: $fecha_commit,
     desplegado_en: $desplegado_en, paso: (if $paso == "" then null else $paso end)}' > "$tmp"
  chmod 644 "$tmp"   # mktemp lo crea 600: que la interfaz lo lea aunque no corra como root
  mv -f "$tmp" "$registro"
}

if [[ $# -gt 1 || ($# -eq 1 && $1 != --reintentar) ]]; then
  echo "uso: desplegar.sh [--reintentar]" >&2; exit 2
fi

# El botón «Reintentar despliegue» de la web deja este pedido: equivale a --reintentar y se consume al tomarlo.
pedido="$datos/runs/despliegue.reintentar"
reintentar=${1:-}
if [ -f "$pedido" ]; then
  rm -f "$pedido"
  reintentar=--reintentar
fi

git fetch --quiet origin main
nuevo=$(git rev-parse origin/main)
if [ "$(campo .commit)" = "$nuevo" ]; then
  [[ $reintentar == --reintentar && $(campo .estado) == fallido ]] || exit 0
fi

conclusion=$(gh run list --branch main --event push --workflow CI --limit 20 --json headSha,conclusion \
  --jq "map(select(.headSha == \"$nuevo\"))[0].conclusion // \"\"")
if [ "$conclusion" != "success" ]; then
  echo "origin/main ${nuevo:0:7}: CI «${conclusion:-sin terminar}», no se despliega"
  exit 0
fi

git reset --hard --quiet "$nuevo"
# Prepara con la imagen candidata mientras la web anterior sigue sirviendo. Tareas conserva la etiqueta
# del último deploy exitoso. Cada paso debe completar antes de sustituir el servicio siguiente.
export OVERSAIGHT_COMMIT="$nuevo" OVERSAIGHT_IMAGEN=oversaight-ui:preparacion
paso=imagen
desplegar() {
  docker compose build ui &&
    paso=migracion && docker compose run --rm --no-deps catalogo &&
    paso=web && docker compose up -d --no-build --no-deps --remove-orphans ui cloudflared &&
    docker image tag "$OVERSAIGHT_IMAGEN" oversaight-ui
}
if ! desplegar; then
  escribir_registro "$nuevo" "$(ahora)" fallido "$paso"
  echo "Falló el despliegue de ${nuevo:0:7}" >&2
  exit 1
fi
escribir_registro "$nuevo" "$(ahora)" desplegado
docker image prune -f
echo "Desplegado ${nuevo:0:7}"
