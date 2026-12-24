# Dataris single-host operations

## Disposable integration verification

Airflow integration uses the maintained [verification Compose definition](../deploy/compose.verify.yaml), selected directly rather than overlaid on the permanent deployment. The verifier creates an execution-labeled project, independent PostgreSQL volumes/network and synthetic credentials, validates the resolved Compose configuration, applies registry migrations through `0025`, initializes Airflow metadata, and removes only that execution's resources on success or failure. The default profile runs the synthetic LocalExecutor probe, cooperative and forced cancellation, and Bronze orphan recovery. A selected scenario initializes only its own application state. Browser mode additionally provisions an isolated Keycloak realm and application state, publishing only ephemeral loopback ports for the browser journey. Before starting the stack, the verifier compares a SHA-256 identity of every packaged `src/dataris` Python file in `dataris-airflow:3.4.0` with the current source tree. A stale image fails early with instructions to rebuild it using `airflow/Dockerfile`; the verifier does not rebuild or deploy canonical Airflow services.

From the repository root in PowerShell, run the preflight and Airflow acceptance:

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow doctor
uv run --locked --no-sync --group test python scripts/verify.py airflow
```

Select one Airflow scenario by placing `--scenario` before the mode:

```powershell
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario probe airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario orphan-recovery airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario cooperative-cancellation airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario forced-cancellation airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario managed-api-acquisition airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario managed-url-acquisition airflow
uv run --locked --no-sync --group test python scripts/verify.py --profile airflow --scenario crawl-acquisition-handoff airflow
```

The supported scenario names include `probe`, `orphan-recovery`, `cooperative-cancellation`, `forced-cancellation`, `managed-api-acquisition`, `managed-url-acquisition`, and `crawl-acquisition-handoff`. The acquisition selectors remain unaccepted: the isolated Airflow stack has no deterministic synthetic public-address fixture wired to the managed application DAGs. The direct PostgreSQL HTTP recovery node now passes its process interruption, exact checkpoint, integrity, changed-source, malformed-range, cancellation, deduplication, and final accounting assertions; this does not establish managed URL/API/crawl worker or quota settlement acceptance. Production SSRF checks remain enabled. The forced cancellation scenario uses a deterministic Bronze child that ignores SIGTERM, then verifies durable cancellation and terminal settlement. The comprehensive default runs all executable scenarios.

Analyze DAGs with Airflow 3.4.0 dependencies and a Linux target using the built image:

```powershell
uv run --locked --no-sync --group test python scripts/verify.py airflow-static
```

For authenticated browser/OIDC acceptance, prepare the existing frontend dependencies with `npm ci --include=dev` in `apps/web` when needed, then run:

```powershell
uv run --locked --no-sync --group test python scripts/verify.py --profile browser doctor
uv run --locked --no-sync --group test python scripts/verify.py browser
```

Verifier scratch data and diagnostics are kept under `.cache/verify/`. Browser acceptance requires Chrome, Node.js, npm and the locked frontend dependencies. Neither profile uses the canonical deployment's volumes, identity, certificates, storage or destination configuration.

Root `compose.yaml` is the sole permanent deployment definition and uses project name `dataris`. It contains the frontend, API, registry PostgreSQL, Keycloak, and Airflow API server, scheduler, DAG processor, and metadata PostgreSQL. Airflow uses LocalExecutor. The browser application is loopback port 8088; the preserved OIDC callback remains on API port 8010, Keycloak on 9080, and Airflow on 8080. Airflow services use the built `dataris-airflow:3.4.0` image; the engine-only CLI remains available through the optional `runtime` profile.

All permanent services use the private `dataris_default` network. Existing persistent volume names are configured explicitly in the ignored `airflow/.env`; in particular, the active registry, Keycloak, certificate, and Airflow metadata volumes keep their existing names. The stale `dataris_postgres-data` volume is not selected. Managed assets use `DATARIS_STORAGE_ROOT/storage`; Airflow task logs use `DATARIS_STORAGE_ROOT/airflow-logs`.

## Configuration and first deployment

Keep `airflow/.env` private and preserve existing values. It supplies the Airflow operator password, Fernet/API keys, database credentials, storage/configuration roots, volume names, public origins, host ports, and optional per-service CPU/memory limits. The operator password map lives at `DATARIS_STORAGE_ROOT/airflow-secrets/simple_auth_manager_passwords.json`; the deployment wrapper creates it without overwriting an existing mismatch, applies owner-only Windows ACLs or Linux file modes, and checks it before startup. Airflow writes this file, so it remains writable. Back it up only through the approved secret store. Do not put credentials in workflow or DAG run configuration.

The existing pilot has populated databases, certificates, and managed storage. Preserve those values and volumes. The optional certificate initializer refuses to overwrite an existing certificate volume; it creates a short-lived local development CA and is not a production certificate issuer. The supported application is loopback-only and uses Keycloak `start-dev`; no public production profile is provided.

### HTTPS ingress profile

The optional `ingress` Compose profile adds the maintained NGINX ingress to this same deployment without changing the loopback-only backend port bindings. It requires an operator-provisioned certificate and private key, an HTTPS public origin, HTTPS OIDC issuer and callback, HTTPS web and allowed origins, initialized secrets, and `DATARIS_COOKIE_SECURE=true`. Keep the TLS private key outside source control and readable only by the deployment operator and Docker. Set `DATARIS_INGRESS_BIND_ADDRESS` to the intended interface; the default is loopback. A public binding requires an operator-managed firewall and trusted TLS certificate. Set the identity provider's external hostname to the HTTPS issuer before starting the application; the existing Keycloak `start-dev` configuration remains development-only and does not establish a supported remote identity service. Airflow is not routed by ingress and must remain host-local because its SimpleAuthManager is for a trusted single operator.

Validate and start the optional ingress with `./deploy/compose.ps1 validate-ingress-config` and `./deploy/compose.ps1 start-ingress`. The command validates TLS files and HTTPS/session configuration before starting ingress. For upgrades, retain the explicit sequence below: review migration plan, capture and verify a recovery set, apply registry and Airflow migrations deliberately, then recreate application services and check readiness. Ordinary startup does not apply schema migrations.

## Clean local database first use

This isolated development procedure exercises a clean CPython/CLI installation against a new local PostgreSQL 17 Compose volume. It uses the development-only certificate initializer and is not a production certificate or deployment procedure. Preserve any existing `.env` or `database.yml`; the commands below assume these root-level files do not already exist. The Compose project name isolates its new named volumes, while root `compose.yaml` supplies `postgres` and `dataris` services; no Airflow service or pilot path is needed.

PowerShell:

```powershell
if ((Test-Path .env) -or (Test-Path database.yml)) { throw 'Preserve existing local configuration; use a new checkout for this first-use example.' }
$secret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$content = "DATARIS_POSTGRES_DB=dataris`nDATARIS_POSTGRES_USER=dataris`nDATARIS_POSTGRES_PASSWORD=$secret`nDATARIS_STORAGE_ROOT=./.local-data`nDATARIS_CONFIG_ROOT=.`n"
[IO.File]::WriteAllText((Join-Path (Get-Location) '.env'), $content, [Text.UTF8Encoding]::new($false))
Copy-Item deploy/database.example.yml database.yml
```

Linux/macOS shell:

```sh
test ! -e .env && test ! -e database.yml
umask 077
local_password=$(openssl rand -hex 32)
printf 'DATARIS_POSTGRES_DB=dataris\nDATARIS_POSTGRES_USER=dataris\nDATARIS_POSTGRES_PASSWORD=%s\nDATARIS_STORAGE_ROOT=./.local-data\nDATARIS_CONFIG_ROOT=.\n' "$local_password" > .env
unset local_password
cp deploy/database.example.yml database.yml
```

Then use Compose to initialize only this new development project's certificate volume and database, check connectivity, explicitly migrate, and plan a read-only registry bundle:

```sh
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile certificate-init run --rm certificate-init
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml up -d --wait postgres
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris db check --config /run/config/deploy/database.example.yml
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm --no-deps --entrypoint alembic dataris -c /opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini upgrade head
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris registry --database-config /run/config/deploy/database.example.yml plan --file /run/config/config/sources/supply-registry.yml --json
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml stop postgres
```

The checked-in `deploy/database.example.yml` uses `DATARIS_POSTGRES_PASSWORD`, supplied by root `.env`; compose mounts it at `/run/config/deploy/database.example.yml`. The local `.env`, `.local-data/`, and named Compose volumes are ignored/preserved operator state. Normal startup does not migrate. The local CA profile is for this isolated development setup only. Run the [portable synthetic demonstration](../docs/demonstration.md) after migration to exercise registration, acquisition, processing, evidence, and product retrieval.

For a first deployment, set up the ignored environment file, configure its roots, credentials, and retained volume names, then run the same wrapper on Windows or native Linux:

```powershell
Copy-Item airflow/.env.example airflow/.env
# Edit airflow/.env before setup.
./deploy/compose.ps1 setup
```

On Linux, use `cp airflow/.env.example airflow/.env` and `pwsh ./deploy/compose.ps1 setup`. The wrapper prepares missing local identity/password files with owner-only permissions, runs the explicit initialization operations, and starts the canonical project. Existing operators preserve their `.env`, credentials, and named volumes. Do not initialize certificates on a retained volume.

## Start, stop, health, and logs

```powershell
./deploy/compose.ps1 start
./deploy/compose.ps1 start-retained
./deploy/compose.ps1 status
./deploy/compose.ps1 ready
./deploy/compose.ps1 logs
./deploy/compose.ps1 stop
```

After initialization, use `./deploy/compose.ps1 start-retained` to start the existing canonical project without rerunning registry migration or Airflow metadata initialization. Use `./deploy/compose.ps1 start` only for the explicit initialization workflow. All required services use the same project and retained volume definitions. Docker sends graceful stop signals and allows PostgreSQL one minute to shut down.

The Airflow API health check reads `/api/v2/monitor/health` and checks its metadata database, scheduler, and DAG processor. Scheduler and DAG processor containers also use heartbeat checks. Docker stdout/stderr uses the `local` log driver with five 10 MB files per service; Airflow task logs persist under `DATARIS_STORAGE_ROOT/airflow-logs` and are included in backup/restore procedures. Check persisted health with:

```powershell
docker inspect --format '{{.State.Health.Status}}' dataris-airflow-api-server-1 dataris-airflow-scheduler-1 dataris-airflow-dag-processor-1 dataris-airflow-postgres-1 dataris-postgres-1 dataris-api-1 dataris-frontend-1 dataris-keycloak-1
```

Airflow history and logs are available through the Airflow API/UI and operator commands:

```powershell
./deploy/compose.ps1 logs
docker exec dataris-airflow-scheduler-1 airflow dags list-runs dataris_gold_nasa_temperature_comparison --limit 20 --output table
docker exec dataris-airflow-scheduler-1 airflow tasks states-for-dag-run dataris_gold_nasa_temperature_comparison manual__m12_nasa_gold_packaged_valid
```
Dataris persists acquisition attempts, processing results, quality evidence, acceptance decisions, product versions, packages, and publication attempts in the registry. Retrieve records with the corresponding `dataris storage acquisition`, `bronze result`, `silver result`, `gold result`, `acceptance show`, `product show`, `package inspect`, and `delivery show` commands. Review sanitized CLI output and persisted outcomes; do not attach raw task logs or payloads to tickets without checking for sensitive material. Correlation IDs include Airflow DAG/run/task IDs and persisted Dataris asset, execution, decision, package, publication, and attempt IDs.

## Explicit database migrations and runtime upgrades

The API and Airflow processes do not migrate as a side effect of starting. The wrapper's `start` command runs the existing explicit, idempotent initialization operations first. For a planned schema upgrade, take a verified backup and run the relevant operation before restarting:

```powershell
./deploy/compose.ps1 migrate-registry
./deploy/compose.ps1 initialize-airflow
```

`initialize-airflow` checks the SimpleAuthManager password file, then runs `airflow db migrate` and ensures the `dataris_io` pool exists. It uses only the Airflow metadata database. `migrate-registry` runs Alembic against the configured Dataris database and explicit migration target. Review the current revision and migration plan before applying a release migration.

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
2. Copy all of `DATARIS_STORAGE_ROOT/storage` and `DATARIS_STORAGE_ROOT/airflow-logs`, including package/publication trees, evidence, staged files, and preserved source assets. Use `robocopy /E /COPY:DAT /DCOPY:DAT /R:1 /W:1` on Windows or `rsync -a` on Linux. Treat nonzero `robocopy` codes below 8 as successful copies only after reviewing the file counts and summary.
3. Copy `airflow/.env` through the secret store or encrypted configuration backup, plus Compose/Dockerfiles and the exact reviewed DAG/configuration revision. Back up private keys and certificates through the approved secret store; record renewal/CA recovery steps rather than placing keys in a general asset archive.
4. Record UTC capture time, database dump SHA-256 values, filesystem manifest/checksums, Git revision, image IDs, and the list of included directories. Keep the databases and files as one labeled set.

The consistent-set procedure depends on quiescing all writers before database and filesystem capture. Independent online database and filesystem copies do not provide cross-system consistency. A restore uses an isolated PostgreSQL instance and a separate restored filesystem tree; verify the Dataris records and the bytes at every restored location before redirecting production services. Do not restore over the retained pilot or reuse its volumes for a drill.

On the retained Windows host, set `DATARIS_BACKUP_ROOT` in the ignored `airflow/.env` to an external directory whose ACL is restricted to the operator, SYSTEM, and Administrators. The backup root must be outside the Git working tree and have enough free space for both databases, managed storage, Airflow logs, and configuration. The reusable wrapper commands are:

```powershell
./deploy/compose.ps1 stop
./deploy/compose.ps1 backup
./deploy/compose.ps1 verify-backup
./deploy/compose.ps1 start-retained
```

`backup` refuses to run while canonical application/workflow services are active. It keeps both PostgreSQL databases running, writes custom-format `pg_dump` files directly into a timestamped `Dataris-Recovery-*` directory, copies managed storage, Airflow logs, protected config, deployment environment, identity files, and the Airflow password file, then writes a SHA-256/size manifest with Git revision and image IDs. Database passwords are passed to short-lived PostgreSQL client containers through process environment and exist only in their private temporary filesystem. `verify-backup` checks every manifest size and hash and runs `pg_restore --list` in an isolated client container for each dump. The wrapper never removes prior recovery sets. Keep private keys/certificates in the approved secret store as described above; they are not included in this general recovery set.

For a bounded restore drill, create uniquely named Docker volumes and an internal-only network for the run, restore the dumps into fresh databases, mount the copied assets read-only, and use a temporary database configuration. Retrieve representative Bronze, Silver, and Gold assets through `dataris storage show`/`storage verify`; compare observed SHA-256 and byte size with the restored registry record. Retrieve the matching processing/acceptance/product/publication records and verify package/publication manifest hashes. Remove only the uniquely named drill container, network, and volumes created by that drill after recording evidence.

The 2026-12-13 bounded drill restored 110 registered assets with exact size and SHA-256 agreement (zero mismatches, 3,921,859 bytes). Registry counts matched for 33 acquisitions, 48 processing executions, 18 acceptance decisions, one Gold product version, 11 packages, nine publications and 23 delivery attempts. Airflow counts matched for 51 DAG runs, 462 task instances, 1,374 Airflow logs and 73 jobs. Bronze, Silver and Gold records and files, including the accepted Gold product, package and completed publication, were retrievable from the isolated restore. Dump hashes and capture notes are in the external recovery set identified in `ROADMAP.md`.

## Failed workflows, retry, and recovery

1. Inspect Compose health and service logs, then Airflow DAG/run/task state and the persisted Dataris acquisition, processing, acceptance, and delivery records.
2. Check input identities/checksums, registered storage paths and free space, the relevant configuration hash, current acceptance dependencies, and destination authorization. The CLI sanitizes expected diagnostics; Airflow task logs may still contain operational context and must be handled as protected records.
3. Retry only after correcting the confirmed cause. Existing asset identity, checksum, execution fingerprint, package fingerprint, and publication records govern reuse. Completed packages/publications are immutable; retry a failed publication as a new recorded attempt according to the existing delivery interface.
4. For a service failure, use `./deploy/compose.ps1 start` to recover in dependency order. For host restart, verify the `dataris` project and all eight service health checks before allowing new workflow submissions.

Do not edit database rows or delete staging directories as a recovery shortcut. Preserve failed and interrupted execution evidence for diagnosis. The platform's idempotent reuse and retry boundaries do not guarantee exactly-once scheduling.

## Deployment security and limits

The low-level Python publication function accepts caller-supplied authorization evidence; it validates scope and structure but cannot authenticate the caller. Treat direct Python publication callers as trusted operator code. The CLI and Airflow path are the supported controlled interfaces; there is no Dataris application authentication/RBAC layer. Airflow 3.4 uses its built-in SimpleAuthManager for the local operator account; the API remains loopback-bound and host access is trusted-operator-only. SimpleAuthManager is intended for development/testing, so this deployment is limited to a single trusted operator on the protected host and is not suitable for a multi-user or remotely exposed Airflow service.

Acquisition redirects and pagination links are constrained to the configured origin, and request bytes/time are bounded. DNS answers are not pinned, private/link-local addresses are not blocked, and a same-origin host can resolve differently between checks and requests. This is not a complete SSRF boundary. Treat configured source hosts and Airflow DAG/config authors as trusted. Enforce outbound destination/port restrictions at the host firewall or controlled egress gateway where the host supports it; allow private-network source access only through explicit reviewed operator configuration and firewall rules. Docker bridge membership alone does not restrict outbound targets. The retained Windows Docker Desktop host has no verified per-container destination egress policy.

S3 delivery remains unavailable. The current NASA Gold product remains publication-restricted because source redistribution rights and scoped project authorization have not been established; it was not published. The M13-C synthetic demonstration verifies one composed Gold-to-publication lineage using original owner-created data and explicit local delivery authorization. This retained run is operational evidence, not a production guarantee. See [source onboarding](../docs/source-onboarding.md) for pilot capacity boundaries.
