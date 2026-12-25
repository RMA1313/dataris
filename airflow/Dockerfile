FROM rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134 AS rclone
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 \
    && test "$(rclone version | head -n 1)" = "rclone v1.76.1" \
    && test "$(sha256sum /usr/local/bin/rclone | cut -d ' ' -f 1)" = "d69718ba75f5b02f1779362f2222a5ca265202bf95ac58f8c6df31f2743619fa"
FROM apache/airflow:3.4.0-python3.12@sha256:818f94affc5bd7ce0be0cc04f2ace09aa8382e65190a73a08881229ff32700cb
ARG AIRFLOW_VERSION=3.4.0
ARG PYTHON_VERSION=3.12
ARG DATARIS_SOURCE_REVISION=unknown
ARG DATARIS_SOURCE_DIRTY=unknown
ARG DATARIS_SOURCE_FINGERPRINT=unknown
LABEL org.dataris.airflow-source=${DATARIS_SOURCE_FINGERPRINT} \
      org.dataris.source-revision=${DATARIS_SOURCE_REVISION} \
      org.dataris.source-dirty=${DATARIS_SOURCE_DIRTY} \
      org.dataris.source-fingerprint=${DATARIS_SOURCE_FINGERPRINT}
COPY --chown=airflow:root pyproject.toml uv.lock README.md /home/airflow/dataris-src/
COPY --chown=airflow:root src /home/airflow/dataris-src/src
COPY --chown=airflow:root src/dataris /home/airflow/.local/lib/python3.12/site-packages/dataris
RUN cd /home/airflow/dataris-src \
    && uv build --wheel --no-sources \
    && uv venv /home/airflow/.venvs/dataris \
    && uv pip install --python /home/airflow/.venvs/dataris/bin/python 'dataris[excel,columnar] @ file:///home/airflow/dataris-src/dist/dataris-0.1.0-py3-none-any.whl' \
    && uv pip install --python /home/airflow/.venvs/dataris/bin/python 'pyright==1.1.408' \
    && rm -rf /home/airflow/dataris-src /home/airflow/.cache/uv
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 999 --gid 0 --home-dir /home/dataris --create-home --shell /bin/bash dataris \
    && true
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
RUN chmod 755 /home/airflow \
    && chmod 755 /home/airflow/.local /home/airflow/.local/bin \
    && chmod 755 /home/airflow/.venvs /home/airflow/.venvs/dataris
ENV PATH="/home/airflow/.venvs/dataris/bin:${PATH}"
ENV PYTHONPATH="/home/airflow/.venvs/dataris/lib/python3.12/site-packages"
USER airflow
RUN dataris --help >/dev/null \
    && python -c "import dataris.configuration; import dataris.execution_owner" \
    && /home/airflow/.local/bin/python -c "import airflow; import dataris.configuration; import dataris.execution_owner; import pint; assert airflow.__version__ == '3.4.0'" \
    && test -f /home/airflow/.venvs/dataris/lib/python3.12/site-packages/dataris/migrations/versions/0025_durable_cancellation.py \
    && /home/airflow/.venvs/dataris/bin/python -m pyright --version
