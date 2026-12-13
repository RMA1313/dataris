# Dataris

<p align="center">
  <img src="assets/branding/logo.png" alt="Dataris" width="300">
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a general-purpose, agent-assisted data engineering platform for acquiring, preserving, assessing, and preparing data from independent sources. Engineering agents can help build and review workflows; routine data processing is performed by explicit, deterministic commands and configurations.

## What it supports

- PostgreSQL-backed registries for sources, datasets, projects, assets, storage locations, processing, acceptance, packages, and delivery records.
- Bounded direct HTTP, paginated API, and web-candidate acquisition with preserved bytes and provenance.
- Bronze discovery and profiling, configured CSV-to-Parquet Silver transformations, and Silver quality and acceptance workflows.
- Package construction and policy-checked local delivery. S3 delivery is not currently available.
- An installable Python CLI and an optional Apache Airflow deployment for scheduling workflows.

Gold provides constrained DuckDB joins and unions over registered, accepted Silver Parquet assets, with immutable output, checksum verification, multi-input lineage, registered Parquet quality evidence, versioned acceptance, and logical data product registration. The [project status](ROADMAP.md) records the operational NASA comparison pilot, its retained evidence, and its delivery restriction.

## Lifecycle

```mermaid
flowchart LR
    A[Source and registry] --> B[Acquire original bytes]
    B --> C[Preserve and verify]
    C --> D[Bronze processing and assessment]
    D --> E[Silver transformation and acceptance]
    E -. implemented, not accepted .-> F[Gold integration]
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
dataris db check --config ./database.yml
```

Schema changes are explicit Alembic operations; normal CLI startup does not migrate. See [deployment and operations](airflow/README.md) for the canonical single-host Compose entry point, recovery procedures, and Airflow operations, and [source onboarding](docs/source-onboarding.md) for the registry and acquisition workflow.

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

## Architecture

The Python package separates acquisition, preservation, registry persistence, processing, acceptance, packaging, and delivery. PostgreSQL stores operational identities and records; configured local filesystem roots hold preserved assets and derived outputs. Airflow schedules CLI operations but is not a runtime dependency of the package. Packaged JSON Schemas define structural contracts, and examples and synthetic interoperability fixtures live in `schemas/`.

AI agents assist engineering work. They are not required for routine execution, and there is no dedicated application API, graphical engineering workbench, or integrated AI runtime.

## Documentation

- [Architecture](ARCHITECTURE.md): component boundaries, persistence, contracts, and design constraints.
- [Roadmap](ROADMAP.md): milestone state, acceptance boundaries, and retained operational evidence.
- [Documentation index](docs/README.md): onboarding, Silver, Airflow, and verification references.
- [Source onboarding](docs/source-onboarding.md): registration and acquisition procedures.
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

The registry, acquisition, Bronze, Silver, packaging, local publication, Airflow, and constrained Gold T08–T10 pilot capabilities have documented implementation and operational evidence at their accepted boundaries. M13-B documents a recoverable single-host deployment with persistent task logs, explicit database operations, and a completed isolated restore drill. The NASA Gold product remains publication-restricted pending source-rights evidence and scoped authorization; synthetic Gold registration and local rclone delivery paths passed focused integration checks. S3 compatibility and GitLab runner execution remain unverified. Pilot measurements do not establish broad scale or production readiness. Refer to [ROADMAP.md](ROADMAP.md) for current status and evidence.

## License

No software license has been selected. Public visibility of this repository does not grant redistribution rights.
