# Dataris single-host operations

`deploy/compose.ps1` is the canonical operator entry point. It keeps the existing Compose projects separate: `dataris-public-pilot` owns the registry PostgreSQL service and its existing named volumes; `airflow` owns the separate Airflow metadata PostgreSQL service and Airflow containers. Airflow uses LocalExecutor. The API binds to `127.0.0.1:8080` by default. Airflow and its Dataris CLI use the same built `dataris-airflow:3.4.0` image; the separate core CLI image is built from this checkout for explicit registry operations.

The Airflow containers join the private `airflow` network and the retained `pilot` network so they can reach the metadata database and the existing registry. The registry PostgreSQL remains on its retained project network and is also reachable by authorized pilot services. The metadata database has no host port. Managed assets remain in `DATARIS_PILOT_ROOT/storage`; the existing core data and certificate volumes are not renamed. Airflow task logs are mounted at `DATARIS_PILOT_ROOT/airflow-logs`.

## Configuration and first deployment

Keep `airflow/.env` private and preserve existing values. It supplies the Airflow operator name/password, Fernet/API keys, the Dataris database role password/name, migration target, existing pilot path/network/volume names, and registered workflow identifiers. The operator password map lives at `DATARIS_PILOT_ROOT/airflow-secrets/simple_auth_manager_passwords.json`; the deployment entry point creates it from `.env`, restricts its Windows ACL, and checks that it matches before startup. Airflow writes this dedicated file, so do not mount it read-only. Back it up only through the approved secret store. Do not put credentials in workflow or DAG run configuration. Ensure `DATARIS_PILOT_ROOT` and `DATARIS_PILOT_CONFIG_ROOT` resolve to the retained operator-controlled directories.

The existing pilot already has populated databases, certificates, and managed storage. Keep its project names, volume names, database credentials, and certificates. Do not run certificate initialization against an existing certificate volume. For a new host, establish and review TLS certificates and source/network access before starting services; the local certificate initializer in `compose.yaml` is a short-lived development CA, not a production certificate issuer.

## Clean local database first use

This isolated development procedure exercises a clean CPython/CLI installation against a new local PostgreSQL 17 Compose volume. It uses the development-only certificate initializer and is not a production certificate or deployment procedure. Preserve any existing `.env` or `database.yml`; the commands below assume these root-level files do not already exist. The Compose project name isolates its new named volumes, while root `compose.yaml` supplies `postgres` and `dataris` services; no Airflow service or pilot path is needed.

PowerShell:

```powershell
if ((Test-Path .env) -or (Test-Path database.yml)) { throw 'Preserve existing local configuration; use a new checkout for this first-use example.' }
$secret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$content = "DATARIS_POSTGRES_DB=dataris`nDATARIS_POSTGRES_USER=dataris`nDATARIS_POSTGRES_PASSWORD=$secret`nDATARIS_PILOT_ROOT=./.local-data`nDATARIS_PILOT_CONFIG_ROOT=.`n"
[IO.File]::WriteAllText((Join-Path (Get-Location) '.env'), $content, [Text.UTF8Encoding]::new($false))
Copy-Item deploy/database.example.yml database.yml
```

Linux/macOS shell:

```sh
test ! -e .env && test ! -e database.yml
umask 077
local_password=$(openssl rand -hex 32)
printf 'DATARIS_POSTGRES_DB=dataris\nDATARIS_POSTGRES_USER=dataris\nDATARIS_POSTGRES_PASSWORD=%s\nDATARIS_PILOT_ROOT=./.local-data\nDATARIS_PILOT_CONFIG_ROOT=.\n' "$local_password" > .env
unset local_password
cp deploy/database.example.yml database.yml
```

Then use Compose to initialize only this new development project's certificate volume and database, check connectivity, explicitly migrate, and plan a read-only registry bundle:

```sh
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile certificate-init run --rm certificate-init
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile local-database up -d --wait postgres
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris db check --config /run/config/deploy/database.example.yml
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm --no-deps --entrypoint alembic dataris -c /opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini upgrade head
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris registry --database-config /run/config/deploy/database.example.yml plan --file /run/config/config/sources/supply-registry.yml --json
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml stop postgres
```

The checked-in `deploy/database.example.yml` uses `DATARIS_POSTGRES_PASSWORD`, supplied by root `.env`; compose mounts it at `/run/config/deploy/database.example.yml`. The local `.env`, `.local-data/`, and named Compose volumes are ignored/preserved operator state. Normal startup does not migrate. The local CA profile is for this isolated development setup only. Run the [portable synthetic demonstration](../docs/demonstration.md) after migration to exercise registration, acquisition, processing, evidence, and product retrieval.

For a first deployment, create the ignored environment file, review all settings, then start the databases, explicitly initialize schemas, and start the application services:

```powershell
Copy-Item airflow/.env.example airflow/.env
# Edit airflow/.env with generated secrets, host paths, volume/network names, and reviewed workflow IDs.
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml --profile certificate-init run --rm certificate-init
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml up -d --wait postgres
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml up -d --wait airflow-postgres
./deploy/compose.ps1 migrate-registry
./deploy/compose.ps1 initialize-airflow
./deploy/compose.ps1 start
```

Certificate initialization is only for a new, empty certificate volume. Existing operators normally use the canonical commands below. Startup never runs either Dataris or Airflow database migrations. The two migration commands are explicit and should follow a verified backup before an upgrade.

## Start, stop, health, and logs

```powershell
./deploy/compose.ps1 start
./deploy/compose.ps1 status
./deploy/compose.ps1 stop
```

`start` waits for both PostgreSQL health checks and then for the Airflow API, scheduler, and DAG processor checks. It builds the runtime images but does not migrate either database. `stop` drains the Airflow application services before stopping their metadata database and then the registry database. Docker sends a graceful stop signal and allows PostgreSQL one minute to shut down. Use `status` after daemon or host restart.

Linux operators can use native Docker Compose commands without PowerShell. Keep the accepted project names, env file, volumes, and network; first edit `airflow/.env.example` to use this host's paths and existing credentials. Before the first Airflow start, create/check the SimpleAuthManager password map without printing its contents:

```sh
set -a
. airflow/.env
set +a
install -d -m 700 "$DATARIS_PILOT_ROOT/airflow-secrets"
python3 - <<'PY'
import json, os
from pathlib import Path

path = Path(os.environ["DATARIS_PILOT_ROOT"]) / "airflow-secrets" / "simple_auth_manager_passwords.json"
expected = {os.environ.get("AIRFLOW_ADMIN_USER", "admin"): os.environ["AIRFLOW_ADMIN_PASSWORD"]}
if path.exists():
    if json.loads(path.read_text(encoding="utf-8")) != expected:
        raise SystemExit("Airflow password map and airflow/.env disagree; preserve or rotate explicitly.")
else:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(expected, stream)
PY
```

Use the native Compose startup, status, log, and shutdown sequence:

```sh
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml up -d --build --wait --wait-timeout 180 postgres
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml up -d --wait --wait-timeout 180 airflow-postgres
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml up -d --build --wait --wait-timeout 300 airflow-api-server airflow-scheduler airflow-dag-processor
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml ps -a
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml ps -a
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml logs --tail=100 postgres
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml logs --tail=100 airflow-postgres airflow-api-server airflow-scheduler airflow-dag-processor
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml stop airflow-api-server airflow-scheduler airflow-dag-processor
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml stop airflow-postgres
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml stop postgres
```

Run the reviewed explicit migrations only after the normal backup procedure. `start` in the recovery section below brings services back in dependency order:

```sh
docker compose --project-name dataris-public-pilot --env-file airflow/.env -f compose.yaml --profile runtime run --rm --no-deps --build --entrypoint alembic dataris -c /opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini upgrade head
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml --profile operations run --rm --no-deps --build airflow-init
docker compose --project-name airflow --env-file airflow/.env -f airflow/compose.yaml up -d --build --wait --wait-timeout 300 airflow-api-server airflow-scheduler airflow-dag-processor
```

The Airflow API health check reads `/api/v2/monitor/health` and checks its metadata database, scheduler, and DAG processor components. The unused triggerer is not part of this LocalExecutor topology. Scheduler and DAG processor containers also use their own Airflow job-heartbeat checks. Check the persisted health states with:

```powershell
docker inspect --format '{{.State.Health.Status}}' airflow-airflow-api-server-1 airflow-airflow-scheduler-1 airflow-airflow-dag-processor-1 airflow-airflow-postgres-1 dataris-public-pilot-postgres-1
```

Airflow task logs survive container replacement in the managed `airflow-logs` directory. Docker's native `local` log driver bounds each service's stdout/stderr logs to five 10 MB files. Airflow task files have no built-in rotation setting; retain them with the managed filesystem and include them in backups. Apply a reviewed filesystem retention policy only after copying logs into the recovery set. The Airflow UI serves task logs; operator diagnostics are also available with:

```powershell
./deploy/compose.ps1 logs
docker exec airflow-airflow-scheduler-1 airflow dags list-runs dataris_gold_nasa_temperature_comparison --limit 20 --output table
docker exec airflow-airflow-scheduler-1 airflow tasks states-for-dag-run dataris_gold_nasa_temperature_comparison manual__m12_nasa_gold_packaged_valid
```

Dataris persists acquisition attempts, processing results, quality evidence, acceptance decisions, product versions, packages, and publication attempts in the registry. Retrieve records with the corresponding `dataris storage acquisition`, `bronze result`, `silver result`, `gold result`, `acceptance show`, `product show`, `package inspect`, and `delivery show` commands. Review sanitized CLI output and persisted outcomes; do not attach raw task logs or payloads to tickets without checking for sensitive material. Correlation IDs include Airflow DAG/run/task IDs and persisted Dataris asset, execution, decision, package, publication, and attempt IDs.

## Explicit database migrations and runtime upgrades

Normal startup does not migrate. Back up first, then run the relevant explicit operation:

```powershell
./deploy/compose.ps1 migrate-registry
./deploy/compose.ps1 initialize-airflow
```

`initialize-airflow` first prepares/checks the configured SimpleAuthManager operator password file, then runs `airflow db migrate` and ensures the `dataris_io` pool exists. It uses the Airflow metadata database only. The service is in the `operations` profile and is not a startup dependency. `migrate-registry` runs Alembic against the Dataris configuration and explicit `DATARIS_MIGRATION_DATABASE` target. Review the migration plan and current revision using the existing PostgreSQL/Alembic procedures before applying a release migration.

To upgrade the runtime, review the source changes and locked dependencies, back up the recovery set, build the new image, run the explicit migrations, then recreate only the Airflow application containers and verify health and a read-only registry retrieval:

```powershell
./deploy/compose.ps1 migrate-registry
./deploy/compose.ps1 initialize-airflow
./deploy/compose.ps1 recreate-airflow
./deploy/compose.ps1 status
```

The Python build base, Airflow base, rclone image, and both PostgreSQL services are pinned to inspected registry manifest digests. The rclone build stage checks v1.76.1 and the verified Linux amd64 executable SHA-256. The locally built Dataris/Airflow images are versioned artifacts derived from this checkout and `uv.lock`; record their image IDs with each release. This supported single-host build targets Linux amd64. Native operator rclone verification on Windows amd64 uses the official archive checksum from rclone's published `SHA256SUMS`; for v1.76.1 the archive digest is `dd427474e0cdb8bf1461c742340c893f153ec7bede92e5c1c80659248ec1dfa8`.

## Backup and restore

Use one maintenance window and one recovery-set directory on a different persistent device or host. Pause workflow submission, confirm there are no running DAG tasks, stop the API/scheduler/DAG processor, and prevent other Dataris writers. While writers remain stopped:

1. Capture PostgreSQL custom-format dumps for both `dataris_pilot` and `airflow` with `pg_dump -Fc` from their respective containers. Use the configured database roles and write files directly into the protected backup directory; do not put passwords on command lines.
2. Copy all of `DATARIS_PILOT_ROOT/storage` and `DATARIS_PILOT_ROOT/airflow-logs`, including package/publication trees, evidence, staged files, and preserved source assets. Use `robocopy /E /COPY:DAT /DCOPY:DAT /R:1 /W:1` on Windows or `rsync -a` on Linux. Treat nonzero `robocopy` codes below 8 as successful copies only after reviewing the file counts and summary.
3. Copy `airflow/.env` through the secret store or encrypted configuration backup, plus Compose/Dockerfiles and the exact reviewed DAG/configuration revision. Back up private keys and certificates through the approved secret store; record renewal/CA recovery steps rather than placing keys in a general asset archive.
4. Record UTC capture time, database dump SHA-256 values, filesystem manifest/checksums, Git revision, image IDs, and the list of included directories. Keep the databases and files as one labeled set.

The consistent-set procedure depends on quiescing all writers before database and filesystem capture. Independent online database and filesystem copies do not provide cross-system consistency. A restore uses an isolated PostgreSQL instance and a separate restored filesystem tree; verify the Dataris records and the bytes at every restored location before redirecting production services. Do not restore over the retained pilot or reuse its volumes for a drill.

For a bounded restore drill, create uniquely named Docker volumes and an internal-only network for the run, restore the dumps into fresh databases, mount the copied assets read-only, and use a temporary database configuration. Retrieve representative Bronze, Silver, and Gold assets through `dataris storage show`/`storage verify`; compare observed SHA-256 and byte size with the restored registry record. Retrieve the matching processing/acceptance/product/publication records and verify package/publication manifest hashes. Remove only the uniquely named drill container, network, and volumes created by that drill after recording evidence.

The 2026-12-13 bounded drill restored 110 registered assets with exact size and SHA-256 agreement (zero mismatches, 3,921,859 bytes). Registry counts matched for 33 acquisitions, 48 processing executions, 18 acceptance decisions, one Gold product version, 11 packages, nine publications and 23 delivery attempts. Airflow counts matched for 51 DAG runs, 462 task instances, 1,374 Airflow logs and 73 jobs. Bronze, Silver and Gold records and files, including the accepted Gold product, package and completed publication, were retrievable from the isolated restore. Dump hashes and capture notes are in the external recovery set identified in `ROADMAP.md`.

## Failed workflows, retry, and recovery

1. Inspect Compose health and service logs, then Airflow DAG/run/task state and the persisted Dataris acquisition, processing, acceptance, and delivery records.
2. Check input identities/checksums, registered storage paths and free space, the relevant configuration hash, current acceptance dependencies, and destination authorization. The CLI sanitizes expected diagnostics; Airflow task logs may still contain operational context and must be handled as protected records.
3. Retry only after correcting the confirmed cause. Existing asset identity, checksum, execution fingerprint, package fingerprint, and publication records govern reuse. Completed packages/publications are immutable; retry a failed publication as a new recorded attempt according to the existing delivery interface.
4. For a service failure, use `./deploy/compose.ps1 start` to recover in dependency order. For host restart, verify Docker has restored both Compose projects and all five health checks before allowing new workflow submissions.

Do not edit database rows or delete staging directories as a recovery shortcut. Preserve failed and interrupted execution evidence for diagnosis. The platform's idempotent reuse and retry boundaries do not guarantee exactly-once scheduling.

## Deployment security and limits

The low-level Python publication function accepts caller-supplied authorization evidence; it validates scope and structure but cannot authenticate the caller. Treat direct Python publication callers as trusted operator code. The CLI and Airflow path are the supported controlled interfaces; there is no Dataris application authentication/RBAC layer. Airflow 3.4 uses its built-in SimpleAuthManager for the local operator account; the API remains loopback-bound and host access is trusted-operator-only. SimpleAuthManager is intended for development/testing, so this deployment is limited to a single trusted operator on the protected host and is not suitable for a multi-user or remotely exposed Airflow service.

Acquisition redirects and pagination links are constrained to the configured origin, and request bytes/time are bounded. DNS answers are not pinned, private/link-local addresses are not blocked, and a same-origin host can resolve differently between checks and requests. This is not a complete SSRF boundary. Treat configured source hosts and Airflow DAG/config authors as trusted. Enforce outbound destination/port restrictions at the host firewall or controlled egress gateway where the host supports it; allow private-network source access only through explicit reviewed operator configuration and firewall rules. Docker bridge membership alone does not restrict outbound targets. The retained Windows Docker Desktop host has no verified per-container destination egress policy.

S3 delivery remains unavailable. The current NASA Gold product remains publication-restricted because source redistribution rights and scoped project authorization have not been established; it was not published. The M13-C synthetic demonstration verifies one composed Gold-to-publication lineage using original owner-created data and explicit local delivery authorization. This retained run is operational evidence, not a production guarantee. See [source onboarding](../docs/source-onboarding.md) for pilot capacity boundaries.
