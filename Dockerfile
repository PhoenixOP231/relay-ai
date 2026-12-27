FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY web/package*.json ./
RUN npm ci --ignore-scripts
COPY web/ ./
RUN npm run lint && npm run build

FROM python:3.13-slim-bookworm AS backend
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache
COPY manage.py ./
COPY relay/ relay/
COPY agent/ agent/
COPY examples/ examples/
COPY --from=frontend /build/dist web/dist/
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RELAY_ENV=production
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python", "checks_health.py"]
COPY checks/health.py checks_health.py
CMD ["uvicorn","relay.asgi:application","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers","--lifespan","off","--limit-concurrency","100"]
