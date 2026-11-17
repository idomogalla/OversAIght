# Entorno reproducible para el pipeline y la evaluación.
#   docker build -t oversaight .
#   docker run --rm -e OPENAI_API_KEY -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" \
#              -v "$PWD/reports:/app/reports" oversaight make all SPLIT=test
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils make git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
WORKDIR /app
COPY Makefile ./
COPY backend ./backend
RUN uv sync --frozen --project backend
COPY data ./data
ENV PATH="/app/backend/.venv/bin:$PATH"
CMD ["make", "help"]
