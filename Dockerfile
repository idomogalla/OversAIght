# Entorno reproducible para el pipeline y la evaluación.
#   docker build -t oversaight .
#   docker run --rm -e OPENAI_API_KEY -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" \
#              -v "$PWD/reports:/app/reports" oversaight make all SPLIT=test
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils make \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock Makefile ./
COPY workflow ./workflow
COPY agent ./agent
COPY src ./src
RUN uv sync --frozen
COPY data ./data
ENV PATH="/app/.venv/bin:$PATH"
CMD ["make", "help"]
