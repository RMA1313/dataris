# Dataris Airflow deployment

This single-host deployment uses Apache Airflow 3.4.0 with LocalExecutor and an isolated PostgreSQL 17 metadata database. Dataris remains a separately installed package inside the Airflow image's private virtual environment; the core package does not depend on Airflow.

Copy `.env.example` to `.env` and provide generated Airflow secrets plus the retained pilot directory. Its `storage/` child is mounted at `/var/lib/dataris`, matching registered roots such as `preserved/` and `evidence/`; `packages/` is the package destination. Set `DATARIS_PILOT_CONFIG_ROOT` to the reviewed pilot configuration directory. The defaults refer to the retained pilot Compose network and certificate volume. Review workflow, Bronze, and subject configs before execution. Direct acquisition is capped by `DATARIS_MAX_ACQUISITION_BYTES` (100 MB by default). Do not commit `.env`.

From the repository root, start the deployment with:

```powershell
docker compose --env-file airflow/.env -f airflow/compose.yaml up -d --build
```

The web API binds to `127.0.0.1:8080` by default. Configure `AIRFLOW_PORT` to change the host port. The initial workflow is manually triggered; set `schedule` in `workflow.json` for a configured schedule. Delivery-only runs supply `delivery_only: true` and `package_id` in DAG run configuration. Airflow task retries may repeat a Dataris CLI operation; Dataris identities, integrity checks, policy enforcement, and publication records govern reuse and delivery outcomes. This deployment does not guarantee exactly-once execution.

Airflow task logs are local and ephemeral in the initial deployment. The `dataris_io` pool has one slot. Keep the Dataris database config and subject authorization references under deployment control; credentials are injected through `.env` and are never placed in DAG run configuration or XCom.

## Bounded capacity evidence (2026-12-12)

The image installs the already declared `excel` and `columnar` extras in the private Dataris environment. The retained ONS CPIH XLSX asset (285,345 bytes) completed discovery (129 declared worksheet rows), profiling, and Bronze technical execution; the existing SCB `Region` quality rule was not applicable, so this is not ONS quality support. A deterministic three-row Parquet fixture (731 bytes) completed format discovery with two declared fields. Parquet capability was verified at the discovery boundary; it was not registered or processed as a production dataset.

The workflow DAG can be instantiated for independent workflow settings with task-level pool slots. A workflow without a destination completes after Bronze processing and explicitly skips packaging/publication. Configured workflows retain their existing quality gate and publication authorization path. Airflow runs `manual__m10_ons_clean` and `manual__m10_nasa_clean` completed independently; NASA completed authorized delivery readback while ONS stopped after Bronze. `manual__m10_failure_isolation` failed at package resolution for an intentionally nonexistent ONS package, while `manual__m10_failure_peer` completed NASA publication/readback. The one-slot `dataris_io` test showed NASA `package` scheduled while ONS `process` occupied the pool, then completed after capacity freed. The retained configuration and pool were restored to one active run per DAG and one slot after the test.

This is an initial single-host boundary, not a broad scale claim. See `docs/source-onboarding.md` for measured sizes, wall times, memory and CPU samples, connection limits, and benchmark limitations. GitLab runner execution and S3 compatibility remain unverified.
