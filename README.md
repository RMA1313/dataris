# Dataris

<p align="center">
  <strong>Dataris</strong>
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a general-purpose, agent-assisted data engineering platform for acquiring, preserving, assessing, and preparing data from independent sources. Engineering agents can help build and review workflows; routine data processing is performed by explicit, deterministic commands and configurations.

## What it supports

- PostgreSQL-backed registries for sources, datasets, projects, assets, storage locations, processing, acceptance, packages, and delivery records.
- Bounded direct HTTP, paginated API, and web-candidate acquisition with preserved bytes and provenance.
- Bronze discovery and profiling, configured CSV-to-Parquet Silver transformations, and Silver quality and acceptance workflows.
- Versioned Gold data products and policy-checked local delivery. S3 delivery is not currently available.
- An installable Python CLI and an optional Apache Airflow deployment for scheduling workflows.

Gold provides constrained DuckDB joins and unions over registered, accepted Silver Parquet assets, with immutable output, checksum verification, multi-input lineage, registered Parquet quality evidence, versioned acceptance, and logical data product registration. The [project status](ROADMAP.md) records the NASA comparison pilot and the separately authorized synthetic Gold publication demonstration; NASA publication remains restricted.

## Lifecycle

```mermaid
flowchart LR
    A[Source and registry] --> B[Acquire original bytes]
    B --> C[Preserve and verify]
    C --> D[Bronze processing and assessment]
    D --> E[Silver transformation and acceptance]
    E --> F[Gold integration and acceptance]
    C --> G[Package accepted version]
    D --> G
    E --> G
    F -. after acceptance .-> G
    G --> H[Authorized local delivery]
```

Each stage records separate execution, quality, acceptance, licensing, and delivery outcomes. A successful command does not by itself accept data or authorize its distribution.

## Quick start

Dataris supports CPython 3.12. From the repository root, install the project and test tools with [uv](https://docs.astral.sh/uv/):

The canonical local environment is `.venv-app`. The PowerShell deployment wrapper selects it automatically; select it for direct `uv` commands too:

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
uv sync --locked --group test
uv run dataris --help
```

On native Linux, use `export UV_PROJECT_ENVIRONMENT="$PWD/.venv-app"` before the same locked commands.

Validate one of the checked-in configuration examples without connecting to a database:

```sh
uv run dataris validate --kind registry --file config/sources/supply-registry.yml --json
```

Database-backed operations require PostgreSQL and a secret-free YAML configuration. Start with [`deploy/database.example.yml`](deploy/database.example.yml), provide its password through the referenced environment variable, then check connectivity:

```sh
docker compose --project-name dataris-quickstart --env-file .env --profile runtime run --rm dataris db check --config /run/config/database.yml
```

For an executable clean local PostgreSQL setup, including secret generation, database configuration, explicit migration, and a basic registry plan, follow [clean local database first use](airflow/README.md#clean-local-database-first-use). These commands use a separate development Compose project and its own new volumes. Schema changes are explicit Alembic operations; normal CLI startup does not migrate. See [deployment and operations](airflow/README.md) for the accepted single-host deployment and recovery procedures, [source onboarding](docs/source-onboarding.md) for registry and acquisition, and [the M13-C demonstration guide](docs/demonstration.md) to run the owned synthetic end-to-end example on a clean local deployment.

## Typical workflow

```sh
# Check command syntax and available operations
uv run dataris registry --help
uv run dataris storage --help
uv run dataris bronze --help
uv run dataris silver --help

# Validate, plan, then explicitly apply a registry bundle
uv run dataris validate --kind registry --file config/sources/supply-registry.yml --json
uv run dataris registry --database-config ./database.yml plan --file config/sources/supply-registry.yml --json
uv run dataris registry --database-config ./database.yml apply --file config/sources/supply-registry.yml --json
```

Registry application writes PostgreSQL state. Storage, processing, acceptance, packaging, and delivery commands require registered identities and their documented configuration. The CLI help is the authoritative command interface; detailed procedures and contracts are linked below.

## Self-hosted application deployment

The root [Compose file](compose.yaml) defines the permanent project `dataris`: the production-built frontend, API, registry PostgreSQL, Keycloak, and Airflow API/scheduler/DAG processor with its metadata PostgreSQL. All services share the private Compose network. Existing databases, certificates, Keycloak data, managed storage, configuration, and Airflow logs are selected by `airflow/.env`; Compose keeps those named volumes and host paths intact. `dataris_postgres-data` from the abandoned local project is not selected.

On Windows, keep the existing ignored `airflow/.env` and `.identity` files, then use the existing wrapper:

```powershell
./deploy/compose.ps1 setup
./deploy/compose.ps1 start
./deploy/compose.ps1 ready
./deploy/compose.ps1 status
./deploy/compose.ps1 logs
./deploy/compose.ps1 credentials
./deploy/compose.ps1 stop
```

The application is <http://127.0.0.1:8088/>. API callback, Keycloak, and Airflow use loopback ports 8010, 9080, and 8080. The API port is retained for the existing OIDC callback; browser API requests use the frontend's same-origin `/api` proxy. Setup preserves existing credentials and creates only missing local configuration. `start` runs the existing explicit registry/Airflow initialization operations and then starts the complete Compose project. `stop`, `status`, `ready`, and `logs` address that same project. Keep the local development profile on loopback; the Keycloak service uses `start-dev` and is not a public production configuration.

For native Linux, install PowerShell 7, Docker Compose, `uv`, and CPython 3.12. Copy `airflow/.env.example` to `airflow/.env`, set secrets and absolute `DATARIS_STORAGE_ROOT` and `DATARIS_CONFIG_ROOT` paths, and provide the deployment's existing configuration files under the configuration root. Preserve the configured database credentials and set volume names to the existing values when reusing a deployment. The example volume names are for a fresh deployment. The same wrapper creates the local identity and Airflow password files with owner-only permissions and performs first-use initialization:

```sh
pwsh ./deploy/compose.ps1 setup
docker compose --env-file airflow/.env ps -a
docker compose --env-file airflow/.env logs --tail=100
docker compose --env-file airflow/.env stop
```

After initialization, `docker compose --env-file airflow/.env up -d` is the normal startup command on Windows and Linux. Host Vite remains available through `npm run dev` as an optional development workflow; it is not part of deployment readiness. The engine-only CLI remains available with the `runtime` profile. CPU and memory values are configurable through per-service `DATARIS_<SERVICE>_CPUS`, `DATARIS_<SERVICE>_MEMORY_LIMIT`, `AIRFLOW_<SERVICE>_CPUS`, and `AIRFLOW_<SERVICE>_MEMORY_LIMIT` variables; unset limits do not impose capacity assumptions.

Run the authenticated persistence browser journey against the ready deployment with `./deploy/compose.ps1 verify-browser`. It checks Chrome, Node/npm, local credentials, API/web readiness, Keycloak authentication, and existing workspace access without creating new records.

Run focused registry verification during debugging, browser acceptance for authenticated UI changes, and comprehensive verification at acceptance boundaries. Recover only abandoned stopped containers with the verifier ownership label:

```powershell
./deploy/compose.ps1 verify-focused
./deploy/compose.ps1 verify-browser
./deploy/compose.ps1 verify-full
./deploy/compose.ps1 recover-verification
```

The verifier selects and checks native rclone 1.76.1 from `DATARIS_RCLONE`, `PATH`, or the documented `C:\tools\rclone-v1.76.1` location. Temporary PostgreSQL containers use unique execution labels, tmpfs storage, and bounded readiness/cleanup. Never use global Docker prune commands. The canonical deployment does not include a public production profile; it remains a loopback development deployment until HTTPS identity, cookie, ingress, and Airflow operator settings are separately established.

## Architecture

The Python package separates acquisition, preservation, registry persistence, processing, acceptance, packaging, and delivery. PostgreSQL stores operational identities and records; configured local filesystem roots hold preserved assets and derived outputs. Airflow schedules CLI operations but is not a runtime dependency of the package. Packaged JSON Schemas define structural contracts, and examples and synthetic interoperability fixtures live in `schemas/`.

The application provides a loopback-bound FastAPI API and a React/TypeScript workbench with Keycloak sign-in, persisted application identities and sessions, audited platform permissions, workspace/project memberships, and registry project associations. AI agents assist engineering work; they are not required for routine execution, and there is no integrated AI runtime.

## Documentation

- [Architecture](ARCHITECTURE.md): component boundaries, persistence, contracts, and design constraints.
- [Roadmap](ROADMAP.md): milestone state, acceptance boundaries, and retained operational evidence.
- [Documentation index](docs/README.md): onboarding, Silver, Airflow, and verification references.
- [Source onboarding](docs/source-onboarding.md): registration and acquisition procedures.
- [First-use demonstration](docs/demonstration.md): run the owned synthetic M13-C workflow on a clean local deployment.
- [Silver standardization](docs/silver-standardization.md): transformation configuration and supported scope.
- [Airflow deployment](airflow/README.md): Compose setup and operating limitations.
- [Agent engineering rules](AGENTS.md): repository contribution and safety guidance.

## Development and verification

Install the locked test group, then run the checks relevant to the change. The offline suite does not require PostgreSQL; persistence changes require the PostgreSQL integration workflow.

```sh
uv lock --check
uv run --locked --group test python scripts/verify.py offline
uv run --locked --group test ruff check .
uv run --locked --group test ruff format --check .
uv run --locked --group test pyright
```

Use `uv run --locked python scripts/verify.py integration` for PostgreSQL integration or `uv run --locked python scripts/verify.py full` for the complete closeout workflow. GitLab CI defines corresponding jobs; runner execution is not asserted by the presence of the configuration.

The CLI, verification script, and Alembic migration environment require CPython 3.12. Run repository commands through `uv run --locked`; Airflow uses its Python 3.12 image and invokes the installed Dataris executable. The CI wheel smoke test selects Python 3.12 explicitly.

Delivery verification requires native rclone 1.76.1. The verifier resolves `DATARIS_RCLONE`, `PATH`, or the standard Windows tools location, checks the executable version before tests, and rejects unexpected skips. Keep the official archive checksum verification evidence with the executable installation; CI verifies the Linux archive SHA-256 before use.

For PowerShell, configure the extracted binary once per session and confirm the selected version before verification:

```powershell
$env:DATARIS_RCLONE = (Resolve-Path 'C:\tools\rclone-v1.76.1\rclone-v1.76.1-windows-amd64\rclone.exe').Path
& $env:DATARIS_RCLONE version
uv run --locked --group test python scripts/verify.py offline
```

## Status and limitations

The initial supported release boundary is a single-host, trusted-operator engine with CLI and Python runtime interfaces, Airflow orchestration, registered acquisition and preservation, Bronze/Silver/Gold engineering, policy-based acceptance, versioned products, authorized local publication, and documented backup/recovery. The retained deployment and a complete synthetic Gold-to-rclone publication chain are verified. NASA redistribution remains unauthorized and was not published. Multi-user authentication/RBAC, a public application API or dedicated frontend, comprehensive SSRF/egress enforcement, S3 acceptance, distributed scalability, GitLab runner execution, and formal security/compliance certification remain unverified or deferred. Pilot evidence does not establish broad scale or production guarantees. See [ROADMAP.md](ROADMAP.md) for the release evidence and known boundaries.

## Release status

The initial pre-1.0 release target is **0.1.0**, under Apache-2.0 for publication as a GitHub pre-release. Python package indexes and container registries are not release channels. See [CHANGELOG](CHANGELOG.md), [contribution guidance](CONTRIBUTING.md), [security reporting](SECURITY.md), and the [licensing decision](docs/licensing-decision.md).

## License

Dataris-owned software is licensed under [Apache-2.0](LICENSE). Third-party components retain their own terms; see [third-party notices](THIRD-PARTY-NOTICES.md). Synthetic demonstration data permission is documented separately.
