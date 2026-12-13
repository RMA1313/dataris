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

```sh
uv sync --locked --group test
uv run dataris --help
```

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

## Web application development

The first application slice exposes only instance health, readiness, and non-sensitive runtime status. It does not expose projects, registry records, assets, or engine operations. Identity-provider and authorization integration remain M14-B work. Use Node.js 22.13 or newer for the frontend. The API container binds to the host loopback address and reuses the retained `dataris-public-pilot` Compose network, PostgreSQL configuration, and certificate volume. The command below selects only the API service; it does not start, recreate, or migrate PostgreSQL.

In PowerShell from the repository root, start the API in one terminal. This local profile requires the existing ignored `airflow/.env` and `airflow/config/database.yml` deployment configuration:

```powershell
$env:DATARIS_API_PORT = '8010'
docker compose --project-name dataris-public-pilot --env-file airflow/.env --profile application up --build -d api
```

In a second terminal, install the locked frontend dependencies and start Vite:

```powershell
Set-Location apps/web
npm ci
$env:DATARIS_API_ORIGIN = 'http://127.0.0.1:8010'
npm run dev
```

Open the workbench at <http://127.0.0.1:5173/>. The status API is <http://127.0.0.1:8010/api/v1/status>, health is <http://127.0.0.1:8010/api/v1/health>, readiness is <http://127.0.0.1:8010/api/v1/ready>, and OpenAPI docs are at <http://127.0.0.1:8010/docs>. Readiness returns `503` when PostgreSQL is unavailable; health remains a process liveness check. Stop Vite with `Ctrl+C`, then stop only the API service:

```powershell
$env:DATARIS_API_PORT = '8010'
docker compose --project-name dataris-public-pilot --env-file airflow/.env --profile application stop api
```

To rerun the real Chromium status, route-refresh, mobile-navigation, API-outage, and recovery journey while both servers are running, install Google Chrome and use `apps/web` with the exact Compose API container name. The check verifies Compose ownership before stopping/restarting that API container and writes screenshots under `apps/web/artifacts/`:

```powershell
Set-Location apps/web
$env:DATARIS_API_CONTAINER = 'dataris-public-pilot-api-1'
npm run verify:browser
```

For local API development and focused checks, install the isolated application group with `uv sync --locked --group application --group test`; launch with `uv run --locked --group application python -m dataris_api` from `apps/api` after setting `DATARIS_DATABASE_CONFIG` to an operator-managed YAML file and providing its referenced secret through the environment. The default process bind is `127.0.0.1:8000`. Normal application startup never runs migrations.

## Architecture

The Python package separates acquisition, preservation, registry persistence, processing, acceptance, packaging, and delivery. PostgreSQL stores operational identities and records; configured local filesystem roots hold preserved assets and derived outputs. Airflow schedules CLI operations but is not a runtime dependency of the package. Packaged JSON Schemas define structural contracts, and examples and synthetic interoperability fixtures live in `schemas/`.

The application foundation provides a loopback-bound FastAPI system-status API and a React/TypeScript engineering workbench. Protected catalog and project data remain outside the unauthenticated API boundary until identity and authorization are implemented. AI agents assist engineering work; they are not required for routine execution, and there is no integrated AI runtime.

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

Delivery verification requires a native rclone executable discoverable through `DATARIS_RCLONE` (absolute path recommended) or `PATH`. Set the variable in every shell or CI job that runs delivery tests. The tests require rclone 1.76.1; unset `DATARIS_RCLONE` causes the focused native-transfer tests to skip, and the bounded verifier rejects unexpected skips. Obtain the matching platform archive from the official rclone release, verify its SHA-256 against that release's checksum file before extraction, and keep the extracted executable at a stable path. CI pins Linux amd64 rclone 1.76.1 and verifies the archive SHA-256 before use.

For PowerShell, configure the extracted binary once per session and confirm the selected version before verification:

```powershell
$env:DATARIS_RCLONE = (Resolve-Path 'C:\tools\rclone-v1.76.1\rclone.exe').Path
& $env:DATARIS_RCLONE version
uv run --locked --group test python scripts/verify.py offline
```

## Status and limitations

The initial supported release boundary is a single-host, trusted-operator engine with CLI and Python runtime interfaces, Airflow orchestration, registered acquisition and preservation, Bronze/Silver/Gold engineering, policy-based acceptance, versioned products, authorized local publication, and documented backup/recovery. The retained deployment and a complete synthetic Gold-to-rclone publication chain are verified. NASA redistribution remains unauthorized and was not published. Multi-user authentication/RBAC, a public application API or dedicated frontend, comprehensive SSRF/egress enforcement, S3 acceptance, distributed scalability, GitLab runner execution, and formal security/compliance certification remain unverified or deferred. Pilot evidence does not establish broad scale or production guarantees. See [ROADMAP.md](ROADMAP.md) for the release evidence and known boundaries.

## Release status

The initial pre-1.0 release target is **0.1.0**, under Apache-2.0 for publication as a GitHub pre-release. Python package indexes and container registries are not release channels. See [CHANGELOG](CHANGELOG.md), [contribution guidance](CONTRIBUTING.md), [security reporting](SECURITY.md), and the [licensing decision](docs/licensing-decision.md).

## License

Dataris-owned software is licensed under [Apache-2.0](LICENSE). Third-party components retain their own terms; see [third-party notices](THIRD-PARTY-NOTICES.md). Synthetic demonstration data permission is documented separately.
