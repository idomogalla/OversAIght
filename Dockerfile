# Entorno reproducible para el pipeline y la evaluación.
#   docker build -t oversaight .
#   docker run --rm -v "$PWD/data:/app/data" -v "$PWD/runs:/app/runs" -v "$PWD/reports:/app/reports" \
#              oversaight uv run oversaight predict --system deterministic --split test --run-name deterministic
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
WORKDIR /app
COPY backend ./backend
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen
COPY data ./data
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uv", "run", "oversaight", "--help"]
