FROM rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134 AS rclone
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 \
    && test "$(rclone version | head -n 1)" = "rclone v1.76.1" \
    && test "$(sha256sum /usr/local/bin/rclone | cut -d ' ' -f 1)" = "d69718ba75f5b02f1779362f2222a5ca265202bf95ac58f8c6df31f2743619fa"
FROM apache/airflow:3.4.0-python3.12@sha256:818f94affc5bd7ce0be0cc04f2ace09aa8382e65190a73a08881229ff32700cb
ARG AIRFLOW_VERSION=3.4.0
ARG PYTHON_VERSION=3.12
COPY --chown=airflow:root pyproject.toml uv.lock README.md /home/airflow/dataris-src/
COPY --chown=airflow:root src /home/airflow/dataris-src/src
COPY --chown=airflow:root src/dataris/execution_owner.py /tmp/dataris-execution-owner.py
RUN cd /home/airflow/dataris-src \
    && uv build --wheel --no-sources \
    && uv venv /home/airflow/.venvs/dataris \
    && uv pip install --python /home/airflow/.venvs/dataris/bin/python 'dataris[excel,columnar] @ file:///home/airflow/dataris-src/dist/dataris-0.1.0-py3-none-any.whl' \
    && mkdir -p /home/airflow/.local/lib/python3.12/site-packages/dataris \
    && cp /tmp/dataris-execution-owner.py /home/airflow/.local/lib/python3.12/site-packages/dataris/execution_owner.py \
    && rm -rf /tmp/dataris-execution-owner.py /home/airflow/dataris-src /home/airflow/.cache/uv
USER root
RUN useradd --uid 999 --gid 0 --home-dir /home/dataris --create-home --shell /bin/bash dataris \
    && true
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
RUN chmod 755 /home/airflow \
    && chmod 755 /home/airflow/.local /home/airflow/.local/bin \
    && chmod 755 /home/airflow/.venvs /home/airflow/.venvs/dataris
ENV PATH="/home/airflow/.venvs/dataris/bin:${PATH}"
USER airflow
RUN dataris --help >/dev/null \
    && python -c "import dataris.execution_owner; print(dataris.execution_owner.__file__)" \
    && /home/airflow/.local/bin/python -c "import airflow; import dataris.execution_owner; assert airflow.__version__ == '3.4.0'" \
    && test -f /home/airflow/.venvs/dataris/lib/python3.12/site-packages/dataris/migrations/versions/0024_execution_process_owners.py
