FROM rclone/rclone:1.76.1 AS rclone
FROM apache/airflow:3.4.0-python3.12
ARG AIRFLOW_VERSION=3.4.0
ARG PYTHON_VERSION=3.12
COPY --chown=airflow:root pyproject.toml uv.lock README.md /home/airflow/dataris-src/
COPY --chown=airflow:root src /home/airflow/dataris-src/src
RUN cd /home/airflow/dataris-src \
    && uv build --wheel --no-sources \
    && uv venv /home/airflow/.venvs/dataris \
    && uv pip install --python /home/airflow/.venvs/dataris/bin/python 'dataris[excel,columnar] @ file:///home/airflow/dataris-src/dist/dataris-0.1.0-py3-none-any.whl' \
    && rm -rf /home/airflow/dataris-src /home/airflow/.cache/uv
USER root
RUN useradd --uid 999 --gid 0 --home-dir /home/dataris --create-home --shell /bin/bash dataris \
    && true
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
RUN chmod 755 /home/airflow \
    && chmod 755 /home/airflow/.local /home/airflow/.local/bin \
    && chmod 755 /home/airflow/.venvs /home/airflow/.venvs/dataris
ENV PATH="/home/airflow/.venvs/dataris/bin:${PATH}"
USER airflow
