# Dataris

<p align="center">
  <img src="assets/branding/logo.png" alt="Dataris" width="320">
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a reusable, agent-assisted data engineering toolkit for acquiring and preparing data from independent sources for multiple projects. It favors established, interoperable tools and small, reusable components over a custom data platform.

The intended flow preserves source data in Bronze, supports progressively standardized and integrated Silver and Gold products, and delivers approved outputs independently of lifecycle stage to local storage or client-owned S3. See [ARCHITECTURE.md](ARCHITECTURE.md) for system boundaries and technology choices, [AGENTS.md](AGENTS.md) for contributor rules, and [ROADMAP.md](ROADMAP.md) for milestone status.

## Engineering foundation

The repository contains architecture, versioned JSON Schema contracts, synthetic fixtures, offline verification, and the installable Dataris runtime package. JSON Schema Draft 2020-12 is the authoritative structural contract; local references are resolved with `jsonschema` and `referencing`, with network retrieval disabled. The implemented runtime boundary and its deferred domain capabilities are recorded in [ARCHITECTURE.md](ARCHITECTURE.md). Adopted interoperability standards and their scope are recorded there as well. The project license remains undecided pending owner authorization.

## Setup and verification

Install `uv` and CPython 3.12. Install the project and test tools from the repository root:

```sh
uv python pin 3.12
uv sync --group test
uv run dataris --help
uv run dataris --version
```

The `dataris` command provides standard help, project-version reporting, and `validate`. `--log-level` selects a standard Python logging level, and `--log-json` writes structured diagnostics to stderr. Validation results remain on stdout; expected input/contract failures return exit code 1 and command-line usage errors return 2. Install the package into an environment with `uv pip install .` to use its console command independently of the repository.

PostgreSQL connectivity uses SQLAlchemy Core 2.0 and Psycopg 3.2. Add a `database` mapping to a YAML file with `host`, `port`, `database`, `username`, and `password_secret`; the latter names an environment variable resolved only when creating the engine. Optional settings are `connect_timeout`, `pool_size`, `max_overflow`, `pool_timeout`, `sslmode`, and `sslrootcert`. TLS defaults to `verify-full`; `disable` is accepted only for localhost/loopback. Run `dataris db check --config PATH` to perform a bounded `SELECT 1`. This checks connectivity only; it does not establish migration readiness or operational authorization. Reusable callers use `DatabaseSettings`, `create_postgres_engine`, `connection`, `transaction`, `check_connection`, and `dispose_engine` from `dataris.database`; engine creation does not connect until use.

Migrations use Alembic 1.16.5 with the packaged script directory `dataris/migrations`. They run only through explicit Alembic commands; normal startup and imports never migrate. Provide `DATARIS_DATABASE_CONFIG` pointing to the same secret-free YAML and `DATARIS_DATABASE_SCHEMA` (default `public`), then invoke `uv run alembic -c <installed-package>/migrations/alembic.ini current`, `history`, `heads`, `upgrade head`, or `check`. Alembic receives no URL or password in its INI. `DATARIS_MIGRATION_DATABASE`, when set, must match the configured database as an additional target assertion. The empty baseline creates only revision tracking; the first domain migration creates the core identity registry. Run one migration owner per target schema at a time; production upgrades require the deployment owner's authorized action. Applied revisions are immutable; recover forward with a reviewed corrective revision. Downgrades require explicit review and are only appropriate for known reversible changes. Migration credentials should be a dedicated least-privilege role, separate from runtime credentials. Migration integration tests are marked `postgres` and use an isolated PostgreSQL 17 database.

The typed registry API is `dataris.registry.Registry`. Callers pass a SQLAlchemy `Connection`, normally from `dataris.database.transaction`, so registration and its relationships share the caller's transaction. `register` accepts the existing identity, source, or collector schema documents; datasets, publishers, and collectors use the current identity envelope, with applicable descriptive metadata supplied through `original_metadata`. It supports idempotent canonical registration, explicitly verified external IDs, lookup, bounded listing, and descriptive updates. Observed external IDs are retained but are not resolvable until marked verified. Scheme and value uniquely identify an external ID. Source dataset links are many-to-many; source collectors are versioned links. Releases use publisher versions only when supplied, otherwise the version must be explicitly unknown; snapshots record observation time and remain preserved; distributions are distinct identities whose access endpoints can be updated while dataset/release/source associations remain stable. `register_project`, `get_project`, and project association methods persist validated project configuration separately from shared source and dataset identities. Project settings and associations belong to one project; references to access or usage policies do not constitute authorization. `preview_project_reconciliation` validates and reports intended changes without writing; `apply_project_reconciliation` applies its plan inside a savepoint within the caller's transaction, adds current references and disables associations removed from configuration without deleting association history or canonical entities. Only explicit UUIDs or verified external identifiers resolve; descriptive candidates remain unresolved. Source configuration preserves safe contract fields and environment references; resolved credentials are rejected. Synthetic integration examples are tests only and are not production source registrations.

## Configuration and secrets

`dataris.configuration.load_yaml(path)` reads one UTF-8 YAML document from the explicit path (relative paths use the caller's current directory), with a 1 MiB limit, safe-tag restrictions, duplicate-key rejection, and a mapping root by default. It parses documents; it does not validate them against domain JSON Schemas. PyYAML's YAML 1.1 implicit typing applies, so quote values such as `yes`, `no`, and date-like strings when they must remain strings.

`compose_settings` applies shallow precedence in this order: application defaults, explicit document, recognized environment overrides, then explicit command-line parameters. Callers select recognized environment keys; there is no automatic environment expansion or recursive merge. Missing keys inherit lower-precedence values, while explicit `null` and empty strings replace them and must be validated by the consuming capability. Source `credential_bindings` remain environment-variable names. Call `resolve_secret(reference)` only at the point a credential is needed; missing and empty variables raise a sanitized `ConfigurationError`. Never serialize resolved values or include them in logs, exceptions, or portable records.

Run the existing engineering verification commands from the repository root:

```sh
uv lock --check
uv sync --locked --group test
uv run --locked --group test pytest -q
uv run --locked --group test ruff check .
uv run --locked --group test ruff format --check .
uv run --locked --group test pyright
```

Real PostgreSQL integration tests are marked `postgres` and require `DATARIS_TEST_DSN` pointing to an isolated PostgreSQL 17 test database. Run them with `uv run --locked --group test pytest -q -m postgres`; tests create and remove uniquely named schemas. When a DSN is unavailable, the existing migration/TLS fixture can launch its own disposable database with `DATARIS_RUN_POSTGRES_TESTS=1`, but tests skipped for lack of a DSN are not acceptance evidence for persistence changes. For full integration acceptance, start a dedicated disposable PostgreSQL 17 container, generate a temporary password, set `DATARIS_TEST_DSN` and `DATARIS_RUN_POSTGRES_TESTS=1`, run `uv run --locked --group test pytest -q`, and remove only that container afterward. The TLS cases also require Docker.

Reusable callables may use `ExecutionContext` and `operation_boundary` from `dataris.execution` to log operation start, successful completion, or sanitized failure with elapsed monotonic time. The context is explicit correlation metadata, not a persisted execution or provenance record. Callers must place only safe scalar values in its optional metadata; resolved secrets, authorization data, signed URLs, and input payloads must not be logged. The boundary preserves exception propagation. CLI expected failures map to process exit 1; domain outcomes and lifecycle acceptance remain separate.

For cached offline contract verification, run `uv run --offline --locked --group test pytest -q` after installation. `uv --offline` prevents uv from accessing the network; it does not create operating-system network isolation. Tests use local schemas and synthetic data and do not retrieve schemas or call external services. Measure executable first-party coverage, including Python subprocesses, with `uv run --locked --group test coverage run -m pytest -q`, `uv run --locked --group test coverage combine`, then `uv run --locked --group test coverage report`; schemas, tests, and experiments are excluded. Docker and other non-Python process execution is outside code coverage; no threshold is set. Run `uv run --script schemas/experiments/measurement_interoperability.py` for the optional PyArrow and Pint interoperability experiment. Run `uv audit --locked --only-group test` periodically to check the locked test dependencies for published vulnerabilities; `uv audit` is experimental in the installed uv version.

The synthetic SSSOM test currently emits upstream LinkML deprecation and Pandas 4 compatibility warnings. They are retained without suppression. Pint's optional typing limitations do not affect the configured Pyright scope and remain deferred.

## Docker Compose

The production-oriented image is pinned to Python 3.12.13 on Debian Bookworm and contains only runtime dependencies. Build it with `docker compose build dataris`; it runs as the unprivileged `dataris` user and defaults to `dataris --help`. Compose uses PostgreSQL 17.12 with a named persistent volume and a health check; it publishes no database port. The `runtime` profile is one-shot: invoke `docker compose run --rm dataris validate --schema https://dataris.invalid/schemas/project.schema.json --file /var/lib/dataris/project.json` or `docker compose run --rm dataris db check --config /run/config/database.yml`. The database configuration is bind-mounted read-only from `DATARIS_CONFIG_ROOT`; persistent application files use `DATARIS_STORAGE_ROOT`, mounted at `/var/lib/dataris`.

Copy `deploy/database.example.yml` into a local config directory. Generate a short-lived synthetic local CA/server cert into the named certificate volume with `docker compose --profile certificate-init run --rm certificate-init`; this opt-in initializer removes the CA private key after issuance. Then start the optional local PostgreSQL service with `docker compose --profile local-database up -d postgres`. The config example uses `verify-full` and `/run/certificates/ca.crt`. For an external PostgreSQL instance, set `host` and `sslrootcert` in the mounted YAML to match its DNS name and trusted CA, and mount a deployment-managed certificate volume at `/run/certificates`. Supply `DATARIS_POSTGRES_PASSWORD` through the process environment or a local ignored `.env` file. Never put real secrets in the tracked example. Compose injects this value into one-shot Dataris containers; avoid printing rendered Compose configuration in shared logs.

Run schema changes only when explicitly requested with `docker compose run --rm --entrypoint /opt/dataris/bin/alembic dataris -c /opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini upgrade head`. Repeat `upgrade head` and use `alembic check` for idempotency and drift verification. Do not remove the named database volume for routine cleanup; `docker compose down` preserves it.
