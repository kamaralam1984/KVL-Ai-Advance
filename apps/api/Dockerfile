# syntax=docker/dockerfile:1
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

FROM base AS deps
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py && pip install . && rm -rf app

FROM base AS runtime
ARG BUILD_VERSION=development
ARG BUILD_COMMIT=unknown
ENV BUILD_VERSION=${BUILD_VERSION} BUILD_COMMIT=${BUILD_COMMIT}
COPY --from=deps /usr/local /usr/local
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
# /data/kb: knowledge-base file volume (Phase 9), owned by the app user so a fresh
# named volume inherits writable permissions.
RUN useradd --system --uid 10001 kvl && chown -R kvl /srv \
    && mkdir -p /data/kb /data/voice && chown kvl /data/kb /data/voice && chmod 700 /data/kb /data/voice
USER kvl
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
