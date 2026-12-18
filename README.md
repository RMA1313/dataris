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

The root [Compose file](compose.yaml) and deployment wrapper use the permanent project `dataris-public-pilot`: the production-built frontend, API, registry PostgreSQL, Keycloak, and Airflow API/scheduler/DAG processor with its metadata PostgreSQL. All services share the private Compose network. Existing databases, certificates, Keycloak data, managed storage, configuration, and Airflow logs are selected by `airflow/.env`; the four named volumes are external so Compose cannot create replacements. `dataris_postgres-data` from the abandoned local project is not selected.

On Windows, keep the existing ignored `airflow/.env` and `.identity` files, then use the existing wrapper:

```powershell
./deploy/compose.ps1 setup
./deploy/compose.ps1 start
./deploy/compose.ps1 start-retained
./deploy/compose.ps1 ready
./deploy/compose.ps1 status
./deploy/compose.ps1 logs
./deploy/compose.ps1 credentials
./deploy/compose.ps1 stop
```

The application is <http://127.0.0.1:8088/>. API callback, Keycloak, and Airflow use loopback ports 8010, 9080, and 8080. The API port is retained for the existing OIDC callback; browser API requests use the frontend's same-origin `/api` proxy, which refreshes Docker DNS after API replacement. Setup preserves existing credentials and creates only missing local configuration. `start-retained` starts or rebuilds the existing deployment without rerunning registry migrations or Airflow metadata initialization. Keep the local development profile on loopback; the Keycloak service uses `start-dev` and is not a public production configuration.

For native Linux, install PowerShell 7, Docker Compose, `uv`, and CPython 3.12. Copy `airflow/.env.example` to `airflow/.env`, set secrets and absolute `DATARIS_STORAGE_ROOT` and `DATARIS_CONFIG_ROOT` paths, and provide the deployment's existing configuration files under the configuration root. Preserve the configured database credentials and volume names when reusing a deployment. The same wrapper creates the local identity and Airflow password files with owner-only permissions and performs first-use initialization:

```sh
pwsh ./deploy/compose.ps1 setup
pwsh ./deploy/compose.ps1 start-retained
pwsh ./deploy/compose.ps1 status
```

Use the deployment wrapper for all service operations so the retained environment file and canonical Compose project are always selected. Host Vite remains available through `npm run dev` as an optional development workflow; it is not part of deployment readiness. The engine-only CLI remains available with the `runtime` profile. CPU and memory values are configurable through per-service `DATARIS_<SERVICE>_CPUS`, `DATARIS_<SERVICE>_MEMORY_LIMIT`, `AIRFLOW_<SERVICE>_CPUS`, and `AIRFLOW_<SERVICE>_MEMORY_LIMIT` variables; unset limits do not impose capacity assumptions.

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

Run `uv run --locked --no-sync --group test python scripts/verify.py --profile offline doctor` before offline checks; select `integration`, `s3`, `airflow`, `browser`, `packaging`, `frontend`, or `full` to inspect additional prerequisites. Set `UV_PROJECT_ENVIRONMENT` to the repository's `.venv-app` before invoking `uv run`. Verification commands use `--no-sync` after checking the lockfile so an unrelated stale `.venv` cannot be repaired or modified as a side effect; install dependencies explicitly with `uv sync --locked --group test` when preparing the environment. The `full` verifier currently covers Python static, offline, and PostgreSQL checks; it does not claim Airflow, S3, or browser acceptance.

```sh
uv lock --check
uv run --locked --group test python scripts/verify.py offline
uv run --locked --group test ruff check .
uv run --locked --group test ruff format --check .
uv run --locked --group test pyright
```

Use `uv run --locked --no-sync --group test python scripts/verify.py integration` for non-S3 PostgreSQL integration, `uv run --locked --no-sync --group test python scripts/verify.py s3` for the owned RustFS plus PostgreSQL S3 suite, or `uv run --locked --no-sync --group test python scripts/verify.py full` for Python static/offline/PostgreSQL closeout. The test marker `s3` keeps endpoint-dependent tests out of focused PostgreSQL runs. GitLab CI defines corresponding jobs; runner execution is not asserted by the presence of the configuration.

The CLI, verification script, and Alembic migration environment require CPython 3.12. Run repository commands through `uv run --locked`; Airflow uses its Python 3.12 image and invokes the installed Dataris executable. The CI wheel smoke test selects Python 3.12 explicitly.

Delivery verification requires native rclone 1.76.1. The verifier resolves `DATARIS_RCLONE`, `PATH`, or the standard Windows tools location, checks the executable version before tests, and rejects unexpected skips. Keep the official archive checksum verification evidence with the executable installation; CI verifies the Linux archive SHA-256 before use.

For PowerShell, configure the extracted binary once per session and confirm the selected version before verification:

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
$env:DATARIS_RCLONE = (Resolve-Path 'C:\tools\rclone-v1.76.1\rclone-v1.76.1-windows-amd64\rclone.exe').Path
& $env:DATARIS_RCLONE version
uv run --locked --no-sync --group test python scripts/verify.py offline
```

When `NODE_ENV=production` is inherited, install frontend development dependencies explicitly with `npm ci --include=dev`; npm otherwise omits TypeScript, ESLint, Vite, and Vitest. Vitest selects test mode in its Vite configuration so React's production build is not used by unit tests.

### Environment issue resolution record (2026-12-18)

| Recurring symptom | Root cause and correction | Current evidence or boundary |
| --- | --- | --- |
| uv attempted to repair an ignored `.venv` and failed on its `lib64` link | Checks now use the existing locked `.venv-app` with `--no-sync` after `uv lock --check`; environment preparation remains explicit `uv sync`. | Python 3.12.13, uv 0.11.28; lock, imports, static checks pass. Ignored stale environments remain preserved. |
| Nested commands or host defaults selected a different Python environment | The verifier and deployment wrapper set `UV_PROJECT_ENVIRONMENT` to `.venv-app`; full verification uses `--no-sync` after lock validation. | Host Python 3.14.6 was not used; locked CPython 3.12.13 ran the checks. |
| Airflow dependencies were unresolved in application Pyright analysis | Airflow is intentionally isolated in its Python 3.12 image; application Pyright stays scoped to first-party application modules. Actual isolated Airflow verification remains unavailable until an owned temporary LocalExecutor profile is implemented. | Pyright passed with zero diagnostics. The canonical image predates the current uncommitted DAG source and was not rebuilt. |
| Python packaging, API inclusion, and installed CLI entrypoints regressed | The existing packaging fixes remain covered by wheel/source build and installed-command regression checks. | Full verification passed; PostgreSQL packaging and native-rclone delivery cases passed. |
| Scrapy imported before its configured Twisted reactor | The crawler worker selects its configured reactor in the lightweight entrypoint before importing Scrapy. | Retained M13-C WSL regression evidence reports all five focused crawler cases passing; no new crawler defect reproduced. |
| PostgreSQL utilities or native tools were missing from `PATH` | Database clients run in the locked PostgreSQL 17 Docker image; native rclone resolves through the documented pinned Windows location. | Docker 29.10.2/Compose 5.8.1 and rclone 1.76.1 were found. Native `psql` remains absent and is not required by the workflow. |
| Windows host could not read a Docker-created TLS CA | Docker wrote Linux-owned files through a Windows bind mount. The fixture now creates its short-lived certificates with locked `cryptography` on the host and retains full certificate verification. | Windows PostgreSQL TLS regression passed trusted and rejected-invalid cases. |
| S3 integration skipped or workspace test lacked credentials | S3 tests now carry a dedicated marker; `verify.py s3` provisions digest-pinned RustFS with unique credentials, tmpfs data, random loopback port, and execution ownership, alongside owned PostgreSQL. | Storage lifecycle, resumable S3 upload, and authenticated workspace storage passed (3 tests); both services cleaned. SMB/NFS remains unverified. |
| Frontend tools disappeared after npm install; React tests failed under production mode | `NODE_ENV=production` causes npm to omit dev dependencies and selects React's production build. Use `npm ci --include=dev`; Vitest config sets test mode. | Node 24.18.0/npm 12.2.0: typecheck, lint, build and 4 tests passed under inherited production `NODE_ENV`. |
| Native tool and environment prerequisites were discovered late | `scripts/verify.py --profile <name> doctor` and `deploy/compose.ps1 doctor -Profile <name>` report profile-specific runtimes, dependencies, Docker, disk, ports, frontend, S3, Airflow, and browser prerequisites without showing secret values. | `offline`, `integration`, `s3`, `frontend`, `packaging`, and `full` profiles checked. The Airflow profile remains a required blocker until isolated Compose acceptance exists. |
| Verification-owned containers could remain after failures | New PostgreSQL and RustFS resources use execution labels, bounded readiness, and exact-owner cleanup. Windows process liveness now uses kernel process handles so confirmed dead-run containers can be recovered. | PostgreSQL and RustFS success cleanup passed; controlled setup failure cleanup is regression-tested. One confirmed abandoned historical container was removed; current verifier resources are clean. |
| Compose configuration could drift from the canonical environment or external volume paths | The existing wrapper loads the ignored environment file explicitly and `validate-config` checks the resolved Compose model without starting services. | `deploy/compose.ps1 validate-config` passed. Canonical persistent volume mappings were left untouched. |
| Browser/OIDC and recovery checks were difficult to distinguish from product acceptance | Browser preflight checks Node/npm, Chrome and local identity; backup verification checks manifest hashes and archive readability without restoring. | Browser journey was not run because it targets persistent application state. Latest configured external recovery set passed `verify-backup`; no restore is claimed. |
| Linux symlink tests cannot run on this Windows filesystem | This is a platform capability limitation; the verifier accepts only the named Windows symlink skip. | Windows integration passed with one expected symlink skip. SMB/NFS and Linux-native behavior are not inferred. |
| Airflow image and current DAG source disagree | The running pilot image predates current uncommitted R04-C code. It reports missing `dataris.execution_owner`; no image rebuild or deployment was performed. | Canonical services and readiness endpoints remain healthy. Isolated Airflow LocalExecutor/task-termination acceptance is not implemented. |
| R04-C process recovery tests fail | The API checkpoint attempt restarts pages 1–3 after recovery; the HTTP checkpoint owner row lacks `http_checkpoint`. These reproduce independently and are product defects. | 89 ordinary PostgreSQL tests passed; 2 failed product regressions; one supported symlink skip. R04-C remains incomplete. |

The host exposes Python 3.14.6 as its default interpreter, but all repository Python verification ran under `.venv-app` CPython 3.12.13. Native `psql` and `rclone` are not on `PATH`; PostgreSQL clients run in the locked Docker image and rclone resolves through the documented pinned Windows location. Browser/OIDC journey and full backup restoration were not run. Offline and integration summaries reflect this environment remediation run; do not interpret them as product FULL acceptance while R04-C remains incomplete.

## Status and limitations

The initial supported release boundary is a single-host, trusted-operator engine with CLI and Python runtime interfaces, Airflow orchestration, registered acquisition and preservation, Bronze/Silver/Gold engineering, policy-based acceptance, versioned products, authorized local publication, and documented backup/recovery. The retained deployment and a complete synthetic Gold-to-rclone publication chain are verified. NASA redistribution remains unauthorized and was not published. Multi-user authentication/RBAC, a public application API or dedicated frontend, comprehensive SSRF/egress enforcement, S3 acceptance, distributed scalability, GitLab runner execution, and formal security/compliance certification remain unverified or deferred. Pilot evidence does not establish broad scale or production guarantees. See [ROADMAP.md](ROADMAP.md) for the release evidence and known boundaries.

## Release status

The initial pre-1.0 release target is **0.1.0**, under Apache-2.0 for publication as a GitHub pre-release. Python package indexes and container registries are not release channels. See [CHANGELOG](CHANGELOG.md), [contribution guidance](CONTRIBUTING.md), [security reporting](SECURITY.md), and the [licensing decision](docs/licensing-decision.md).

## License

Dataris-owned software is licensed under [Apache-2.0](LICENSE). Third-party components retain their own terms; see [third-party notices](THIRD-PARTY-NOTICES.md). Synthetic demonstration data permission is documented separately.
