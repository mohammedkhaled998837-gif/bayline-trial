FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

ENV PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 10001 bayline \
    && mkdir -p /data \
    && chown bayline:bayline /data
USER bayline
WORKDIR /data

VOLUME ["/data"]
ENTRYPOINT ["bayline"]
CMD ["--help"]

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD ["bayline", "--db", "/data/site.db", "health"]
