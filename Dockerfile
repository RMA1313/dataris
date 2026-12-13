# syntax=docker/dockerfile:1
FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS build
RUN pip install --no-cache-dir uv==0.11.28
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /build
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv build --wheel --no-sources

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_PROJECT_ENVIRONMENT=/opt/dataris
COPY --from=build /usr/local/bin/uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY --from=build /build/dist /wheels
RUN uv sync --locked --no-dev --no-install-project \
    && wheel_path="$(find /wheels -maxdepth 1 -name '*.whl' -print -quit)" \
    && uv pip install --python /opt/dataris/bin/python "${wheel_path}[columnar]" \
    && rm -rf /wheels /root/.cache/uv \
    && groupadd --system dataris \
    && useradd --system --gid dataris --home-dir /home/dataris --create-home dataris \
    && mkdir -p /var/lib/dataris \
    && chown dataris:dataris /var/lib/dataris \
    && chmod -R a-w /opt/dataris
ENV PATH="/opt/dataris/bin:${PATH}"
USER dataris:dataris
VOLUME ["/var/lib/dataris"]
ENTRYPOINT ["dataris"]
CMD ["--help"]
