# Public demo on a Hugging Face Space (Docker SDK). Keyless: the rule model (stub) only, no API key in the image.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_CACHE_DIR=/tmp/uv-cache \
    PILL_PUBLIC=1 PORT=7860 LANGSMITH_TRACING=false PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev && chmod -R a+rX /app
# HF runs the container as uid 1000: everything it writes goes under /tmp
USER 1000
EXPOSE 7860
CMD ["/app/.venv/bin/python", "-m", "agent.web", "--host", "0.0.0.0"]
