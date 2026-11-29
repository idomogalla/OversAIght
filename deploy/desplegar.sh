#!/usr/bin/env bash
# Lleva el servidor a origin/main si el CI de ese commit pasó y reconstruye la interfaz. Lo corre
# oversaight-deploy.timer cada 5 minutos (deploy/README.md). Los datos están fuera del clon: `reset --hard` no
# los toca.
set -euo pipefail
cd "$(dirname "$0")/.."

git fetch --quiet origin main
actual=$(git rev-parse HEAD)
nuevo=$(git rev-parse origin/main)
[ "$actual" = "$nuevo" ] && exit 0

conclusion=$(gh run list --branch main --event push --workflow CI --limit 20 --json headSha,conclusion \
  --jq "map(select(.headSha == \"$nuevo\"))[0].conclusion // \"\"")
if [ "$conclusion" != "success" ]; then
  echo "origin/main ${nuevo:0:7}: CI «${conclusion:-sin terminar}», no se despliega"
  exit 0
fi

git reset --hard --quiet "$nuevo"
docker compose up -d --build --remove-orphans
docker image prune -f
echo "Desplegado ${nuevo:0:7}"
