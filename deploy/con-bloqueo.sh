#!/usr/bin/env bash
# El descriptor permanece abierto en el proceso que ejecuta Compose.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
datos=$(sed -n 's/^OVERSAIGHT_DATOS=//p' .env | tail -n 1)
[ -n "$datos" ] || { echo "falta OVERSAIGHT_DATOS en .env" >&2; exit 1; }
exec 9>"$datos/runs/.desplegar.lock"
flock 9
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  if [[ ${1:-} == --tareas ]]; then
    shift
    registro="$datos/runs/despliegue.json"
    if [[ -f "$registro" ]]; then
      estado=$(jq -r '.estado // "desplegado"' "$registro")
      if [[ "$estado" == fallido ]]; then
        echo "Tareas pospuestas hasta que se complete el despliegue."
        exit 0
      fi
    fi
  fi
  exec "$@"
fi
