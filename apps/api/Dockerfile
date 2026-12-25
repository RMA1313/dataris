# syntax=docker/dockerfile:1
FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

ARG DATARIS_SOURCE_REVISION=unknown
ARG DATARIS_SOURCE_DIRTY=unknown
ARG DATARIS_SOURCE_FINGERPRINT=unknown
LABEL org.dataris.source-revision=${DATARIS_SOURCE_REVISION} \
      org.dataris.source-dirty=${DATARIS_SOURCE_DIRTY} \
      org.dataris.source-fingerprint=${DATARIS_SOURCE_FINGERPRINT}

RUN pip install --no-cache-dir uv==0.11.28 \
    && groupadd --system dataris \
    && useradd --system --gid dataris --home-dir /home/dataris --create-home dataris

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/apps/api \
    DATARIS_APPLICATION_ROOT=/app/apps/api \
    UV_PROJECT_ENVIRONMENT=/opt/dataris \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/opt/dataris/bin:${PATH}"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY apps/api ./apps/api

RUN uv sync --locked --no-dev --group application --extra columnar \
    && chown -R root:root /app /opt/dataris \
    && chmod -R a-w /app /opt/dataris

USER dataris:dataris
EXPOSE 8000
CMD ["uvicorn", "dataris_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
