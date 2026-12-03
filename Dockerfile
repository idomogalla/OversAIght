# syntax=docker/dockerfile:1
# Imagen del sistema: solo el paquete `oversaight`, sin nada de experimentos (esos tienen su propia imagen en
# backend/experimentos/Dockerfile). data/, artifacts/ y runs/ se montan al correr. Comandos: README.md, «Docker».
# Para construir con el SHA del clon, seguí los ejemplos de README.md o, en el servidor, deploy/README.md.

# El primer deploy puede arrancar con el script anterior, que todavía no pasa el argumento.
FROM python:3.13-slim-trixie AS revision
ARG OVERSAIGHT_COMMIT
RUN --mount=type=bind,target=/fuente python /fuente/deploy/commit_imagen.py > /COMMIT_IMAGEN

# prod: el paquete con Docling en CPU y sus modelos, sin el grupo dev ni poppler. Corre sin red.
FROM python:3.13-slim-trixie AS prod
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
# Dependencias primero: un cambio de código no vuelve a bajar torch ni los modelos. Con --frozen, uv instala
# `oversaight` desde el lock sin el pyproject de experimentos: no entra nada de ahí.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package oversaight --extra cpu
ENV PATH="/app/.venv/bin:$PATH" DOCLING_ARTIFACTS_PATH=/opt/docling/models
# Modelos de Docling (layout, TableFormer y OCR en español): la corrida no usa red. Sin onnxruntime ni easyocr
# instalados, el OCR automático usa RapidOCR sobre torch.
RUN docling-tools models download layout tableformer rapidocr --rapidocr-backend-lang torch:es \
        -o "$DOCLING_ARTIFACTS_PATH"
COPY backend/src/oversaight ./backend/src/oversaight
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package oversaight --extra cpu
COPY config/sistema ./config/sistema
# `uv run` no vuelve a sincronizar el entorno (usaría la red) y Hugging Face no intenta conectarse.
ENV UV_NO_SYNC=1 HF_HUB_OFFLINE=1
COPY --from=revision /COMMIT_IMAGEN /app/COMMIT_IMAGEN
ARG OVERSAIGHT_COMMIT
ENV OVERSAIGHT_COMMIT=${OVERSAIGHT_COMMIT}
CMD ["oversaight", "--help"]

# dev: prod más el grupo dev, para trabajar con el repo montado en /app. No copia tests ni documentos.
FROM prod AS dev
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package oversaight --extra cpu

# ui: prod más el extra `ui` y frontend/, la interfaz HITL del servidor (compose.yaml). Trae también la CLI, que
# usa el servicio `tareas`.
FROM prod AS ui
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package oversaight --extra cpu --extra ui
COPY frontend ./frontend
COPY .streamlit ./.streamlit
EXPOSE 8501
CMD ["streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
