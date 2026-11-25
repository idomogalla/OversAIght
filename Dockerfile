# syntax=docker/dockerfile:1
# Imagen del sistema: solo el paquete `oversaight`, sin nada de experimentos (esos tienen su propia imagen en
# backend/experimentos/Dockerfile). data/, artifacts/ y runs/ se montan al correr. Comandos: README.md, «Docker».
#   docker build --target prod -t oversaight .
#   docker build --target dev -t oversaight-dev .

# prod: el paquete y sus dependencias de ejecución, sin el grupo dev ni poppler. Corre sin red.
FROM python:3.13-slim-trixie AS prod
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
# Con --frozen, uv instala `oversaight` desde el lock sin el pyproject de experimentos: no entra nada de ahí.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package oversaight
COPY backend/src/oversaight ./backend/src/oversaight
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package oversaight
# `uv run` no vuelve a sincronizar el entorno (usaría la red).
ENV PATH="/app/.venv/bin:$PATH" UV_NO_SYNC=1
# El paquete todavía no tiene CLI: la imagen comprueba que se importa.
CMD ["python", "-c", "import oversaight"]

# dev: prod más el grupo dev, para trabajar con el repo montado en /app. No copia tests ni documentos.
FROM prod AS dev
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package oversaight
