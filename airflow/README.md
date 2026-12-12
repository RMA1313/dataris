# Dataris Airflow deployment

This single-host deployment uses Apache Airflow 3.4.0 with LocalExecutor and an isolated PostgreSQL 17 metadata database. Dataris remains a separately installed package inside the Airflow image's private virtual environment; the core package does not depend on Airflow.

Copy `.env.example` to `.env` and provide generated Airflow secrets plus the retained pilot directory. Its `storage/` child is mounted at `/var/lib/dataris`, matching registered roots such as `preserved/` and `evidence/`; `packages/` is the package destination. Set `DATARIS_PILOT_CONFIG_ROOT` to the reviewed pilot configuration directory. The defaults refer to the retained pilot Compose network and certificate volume. Review workflow, Bronze, and subject configs before execution. Direct acquisition is capped by `DATARIS_MAX_ACQUISITION_BYTES` (100 MB by default). Do not commit `.env`.

From the repository root, start the deployment with:

```powershell
docker compose --env-file airflow/.env -f airflow/compose.yaml up -d --build
```

The web API binds to `127.0.0.1:8080` by default. Configure `AIRFLOW_PORT` to change the host port. The initial workflow is manually triggered; set `schedule` in `workflow.json` for a configured schedule. Delivery-only runs supply `delivery_only: true` and `package_id` in DAG run configuration. Airflow task retries may repeat a Dataris CLI operation; Dataris identities, integrity checks, policy enforcement, and publication records govern reuse and delivery outcomes. This deployment does not guarantee exactly-once execution.

Airflow task logs are local and ephemeral in the initial deployment. The `dataris_io` pool has one slot. Keep the Dataris database config and subject authorization references under deployment control; credentials are injected through `.env` and are never placed in DAG run configuration or XCom.
