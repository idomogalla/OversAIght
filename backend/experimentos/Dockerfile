# syntax=docker/dockerfile:1
# Imagen de experimentos: reproduce las fichas de reports/experimentos/ con el pipeline y la ingesta con Docling en
# CPU, sin red. Sin tests ni dependencias de desarrollo: los tests corren en local y en CI. data/, artifacts/ y
# runs/ se montan al correr. Se construye desde la raíz del repo:
#   docker build -f backend/experimentos/Dockerfile -t oversaight-exp .
# Comandos: README.md, sección «Docker».
# Debian fija (trixie): su poppler 25.03 da en los 126 informes el mismo texto que la 25.07 de EXP-001.
# Otra Debian trae otro poppler y cambia el texto (la 26.11 cambia 83 de 126): medir antes de subirla.
FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
# Dependencias primero: un cambio de código no vuelve a bajar torch ni los modelos. Con miembros del workspace,
# --no-install-workspace deja afuera los dos paquetes; --frozen porque el lock no se valida sin su código.
COPY pyproject.toml uv.lock .python-version ./
COPY backend/experimentos/pyproject.toml ./backend/experimentos/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package oversaight-experimentos --extra cpu
ENV PATH="/app/.venv/bin:$PATH" \
    DOCLING_ARTIFACTS_PATH=/opt/docling/models \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken
# Modelos de Docling (layout, TableFormer, OCR en español) y vocabulario de tiktoken: la corrida no usa red.
# Sin onnxruntime ni easyocr instalados, el OCR automático usa RapidOCR sobre torch.
RUN docling-tools models download layout tableformer rapidocr --rapidocr-backend-lang torch:es \
        -o "$DOCLING_ARTIFACTS_PATH" \
    && python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
COPY backend ./backend
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package oversaight-experimentos --extra cpu
COPY config ./config
# `uv run` no vuelve a sincronizar el entorno (usaría la red) y Hugging Face no intenta conectarse.
ENV UV_NO_SYNC=1 HF_HUB_OFFLINE=1
CMD ["uv", "run", "oversaight-exp", "--help"]
