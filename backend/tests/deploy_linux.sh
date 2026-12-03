#!/usr/bin/env bash
# Ensayo del deploy y de los ExecStart sobre un clon y datos descartables, sin red ni Docker.
set -euo pipefail
raiz=$(cd "$(dirname "$0")/../.." && pwd)
ensayo=$(mktemp -d)
trap 'rm -rf -- "$ensayo"' EXIT
cd "$ensayo"
mkdir -p clon/deploy datos/runs bin
cp "$raiz"/deploy/*.sh "$raiz"/deploy/*.service clon/deploy/
sed -i 's/\r$//' clon/deploy/*
printf 'OVERSAIGHT_DATOS=%s/datos\n' "$ensayo" > clon/.env
git init -q -b main clon
git -C clon add deploy
git -C clon -c user.name=Prueba -c user.email=prueba@localhost -c commit.gpgsign=false commit -qm "Ensayo"
git clone -q --bare clon remoto
git -C clon remote add origin "$ensayo/remoto"
export ENSAYO="$ensayo" PATH="$ensayo/bin:$PATH"
cat > bin/docker <<'FIN'
#!/bin/sh
set -e
# Todos los caminos deben poseer el lock durante la ejecución de Docker.
if flock -n "$ENSAYO/datos/runs/.desplegar.lock" true; then exit 42; fi
echo "$*" >> "$ENSAYO/docker.log"
case "$*" in "compose up"*) test -f "$ENSAYO/permitir" ;; esac
case "$*" in "compose run --rm --no-deps catalogo") test -f "$ENSAYO/catalogo-listo" ;; esac
FIN
printf '#!/bin/sh\necho success\n' > bin/gh
chmod +x bin/docker bin/gh
cd clon
unidad_instalada() {
    local unidad=$1 linea
    local -a orden
    linea=$(sed -n 's/^ExecStart=//p' "deploy/oversaight-$unidad.service")
    linea=${linea//\/srv\/oversaight\//"$PWD/"}
    linea=${linea//\/usr\/bin\/docker/docker}
    read -ra orden <<< "$linea"
    "${orden[@]}"
}
registro="$ensayo/datos/runs/despliegue.json"
if bash deploy/desplegar.sh; then exit 1; fi
sha=$(git rev-parse HEAD)
jq -e --arg sha "$sha" '.estado == "fallido" and .paso == "migracion" and .commit == $sha and (.desplegado_en | length > 0)' "$registro"
bash deploy/desplegar.sh
if grep -Eq '^compose up|^image tag' "$ensayo/docker.log"; then exit 1; fi
touch "$ensayo/catalogo-listo"
if bash deploy/desplegar.sh --reintentar; then exit 1; fi
jq -e '.estado == "fallido" and .paso == "web"' "$registro"
bash deploy/desplegar.sh
test "$(grep -c '^compose up' "$ensayo/docker.log")" -eq 1
unidad_instalada tareas
if grep -q 'run --rm tareas$' "$ensayo/docker.log"; then exit 1; fi
unidad_instalada respaldo
grep -q 'run --rm tareas oversaight respaldar$' "$ensayo/docker.log"
touch "$ensayo/permitir"
# El botón de la web deja el pedido y el timer lo toma como --reintentar.
date -Iseconds > "$ensayo/datos/runs/despliegue.reintentar"
bash deploy/desplegar.sh
test ! -e "$ensayo/datos/runs/despliegue.reintentar"
jq -e --arg sha "$sha" '.estado == "desplegado" and .paso == null and .commit == $sha' "$registro"
test "$(grep -c '^compose up' "$ensayo/docker.log")" -eq 2
test "$(grep -c '^image tag oversaight-ui:preparacion oversaight-ui$' "$ensayo/docker.log")" -eq 1
unidad_instalada tareas
grep -q 'run --rm tareas$' "$ensayo/docker.log"
