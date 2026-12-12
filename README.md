# Dataris

<p align="center">
  <img src="assets/branding/logo.png" alt="Dataris" width="320">
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a reusable, agent-assisted data engineering toolkit for acquiring and preparing data from independent sources for multiple projects. It favors established, interoperable tools and small, reusable components over a custom data platform.

The intended flow preserves source data in Bronze, supports progressively standardized and integrated Silver and Gold products, and delivers approved outputs independently of lifecycle stage to local storage or client-owned S3. See [ARCHITECTURE.md](ARCHITECTURE.md) for system boundaries and technology choices, [AGENTS.md](AGENTS.md) for contributor rules, and [ROADMAP.md](ROADMAP.md) for milestone status.

## Engineering foundation

The repository contains architecture, versioned JSON Schema contracts, synthetic fixtures, offline verification, and the installable Dataris runtime package. JSON Schema Draft 2020-12 is the authoritative structural contract; local references are resolved with `jsonschema` and `referencing`, with network retrieval disabled. The implemented runtime boundary and its deferred domain capabilities are recorded in [ARCHITECTURE.md](ARCHITECTURE.md). Adopted interoperability standards and their scope are recorded there as well. The project license remains undecided pending owner authorization.

Configured local storage roots support inspection through `dataris.local_storage`: `resolve_local_path` resolves a portable location beneath a configured root and checks resolved filesystem containment; `inspect_file` streams SHA-256 and byte size with bounded reads; `inspect_location` records location-scoped evidence through `AssetRegistry`. Inspection detects common observable file changes through descriptor and path metadata checks. Path resolution and metadata checks cannot eliminate all races with concurrent filesystem changes; callers should restrict write access to managed roots during inspection. Expected checksums and sizes remain unchanged.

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

### Registry CLI

The CLI supports backward-compatible project reconciliation and declarative multi-entity onboarding. Bundles use `kind: registry_configuration` and the existing publisher, collector, dataset, source, release, distribution, and project contracts. Dependencies register in publisher/collector/dataset/source/release/distribution/project order. References resolve only by canonical UUID or verified external identifier. A name is descriptive and is never resolved automatically. Validate without a database, then preview and explicitly apply:

```powershell
dataris validate --kind project --file .\project.yml --json
dataris registry --database-config .\database.yml plan --file .\project.yml --json
dataris registry --database-config .\database.yml apply --file .\project.yml --json
dataris validate --kind registry --file .\config\sources\supply-registry.yml --json
dataris registry --database-config .\database.yml plan --file .\config\sources\supply-registry.yml --json
dataris registry --database-config .\database.yml apply --file .\config\sources\supply-registry.yml --json
dataris registry --database-config .\database.yml list dataset --limit 50 --json
dataris registry --database-config .\database.yml show dataset 550e8400-e29b-41d4-a716-446655440011 --json
dataris registry --database-config .\database.yml resolve dataset --external-id https://example.org/id=123 --json
```

`plan` is read-only; `apply` revalidates registry state and applies a complete bundle inside a transaction/savepoint. Any unresolved reference or conflict prevents writes or rolls back the entire bundle. Repeated application is idempotent. Listing is bounded to 200 rows per request. External identifier resolution matches only identifiers already verified in the registry. The maintained Supply example registers portal references and unknown publisher release versions. Its AGROVOC Core ZIP endpoint is a direct acquisition candidate; release identity, publisher checksum, and redistribution authorization remain unknown. The four sources remain disabled and retain a collector discovery hint without a fabricated collector descriptor.

### Storage and asset CLI

Storage commands use the same PostgreSQL configuration and JSON output as the registry CLI. A storage-root document follows `schemas/storage.schema.json`; filesystem access and delivery authorization remain configuration and operational responsibilities. Registration accepts one explicitly selected existing file and its managed relative path, hashes it without changing the source, and requires its canonical dataset and storage-root identities. Repeat a registration with the same asset UUID and location to get the existing record. SHA-256 matches under different asset UUIDs are returned as reusable candidates; they remain separate logical assets unless a caller explicitly uses the existing asset identity to register another verified location.

```powershell
dataris storage --database-config .\database.yml register-root --file .\storage-root.json --json
dataris storage --database-config .\database.yml file-check --storage-id 550e8400-e29b-41d4-a716-446655440012 --relative-path observations.csv --json
dataris storage --database-config .\database.yml register-file --asset-id 550e8400-e29b-41d4-a716-446655440013 --dataset-id 550e8400-e29b-41d4-a716-446655440011 --storage-id 550e8400-e29b-41d4-a716-446655440012 --file .\supply\observations.csv --relative-path observations.csv --provenance-ref source-record://approved-selection --json
dataris storage --database-config .\database.yml show 550e8400-e29b-41d4-a716-446655440013 --json
dataris storage --database-config .\database.yml find --sha256 <observed-sha256> --json
dataris storage --database-config .\database.yml verify <location-uuid> --json
dataris storage --database-config .\database.yml check --json
dataris storage --database-config .\database.yml check --apply --json
dataris storage --database-config .\database.yml dataset 550e8400-e29b-41d4-a716-446655440011 --json
dataris storage --database-config .\database.yml acquire 8b4c7ec2-0d8a-4b19-85e5-9f669dfba451 --storage-id <storage-uuid> --max-bytes 100000000 --json
dataris storage --database-config .\database.yml acquisition <acquisition-uuid> --json
```

`check` examines registered locations only and is read-only by default. `--apply` records the observed availability and verification result after identity revalidation. Findings produce exit status 1; malformed requests and operational failures produce sanitized diagnostics. No storage command performs directory scans, physical deduplication, deletion, or relocation.

`acquire` accepts a registered distribution ID and registered local storage ID. It streams HTTP(S) response bytes into operation-owned staging with bounded memory, explicit connection/read timeouts, capped retries for transient transport and HTTP failures, and optional expected size/SHA-256 checks from distribution metadata. Finalization uses the existing full-content integrity and atomic publication path. Attempt records preserve the source and distribution references, sanitized URL, outcome, response metadata, observed byte size and SHA-256. API pagination, incremental checkpoints, and resumable range requests are outside this direct-file workflow.

### Bronze processing

`dataris bronze run` accepts a registered finalized asset, a validated Bronze YAML configuration, and a registered `derived_outputs` root that permits read/write access. The command rehashes a registered source location before and after processing, writes one portable JSON evidence bundle under `bronze/`, registers that bundle as a supporting-evidence asset, and persists the processing execution. Retrieve the stored result with `dataris bronze result`. A successful technical execution does not accept the dataset; stage outcomes and quality measurement scope remain explicit. The accepted processing contract currently marks reuse eligibility unknown, so equal fingerprints do not cause reuse.

### Silver standardization

`dataris silver run` converts a registered finalized CSV to a distinct registered Parquet derived asset using an explicit JSON or YAML configuration. PyArrow writes Zstandard-compressed Parquet in bounded batches. Structural and semantic runs have separate transformation identities. Semantic rules support explicit exact mappings, canonical concept identifiers, configured Unicode normalization, and Pint unit conversion; unknown and ambiguous values are never inferred. Processing evidence records original asset references and hashes, effective configuration, rule identity/version/authority/provenance, outcome counts, and separate quality and acceptance outcomes. Only CSV input and Parquet output are supported, and successful transformation does not establish Silver quality acceptance. See [Silver standardization](docs/silver-standardization.md) for configuration and limits.

```yaml
contract_version: "1.0"
kind: bronze_processing
policy_ref: "dataris:bronze"
policy_version: "1"
rules:
  - rule_ref: "identifier-required"
    kind: required
    target: id
limits:
  sample_size: 1000
  max_scan_rows: 1000000
  max_scan_bytes: 268435456
  max_violations: 20
  max_unique_values: 1000000
```

```powershell
dataris bronze --database-config .\database.yml run <asset-uuid> --configuration .\bronze.yml --evidence-storage-id <derived-output-storage-uuid> --json
dataris bronze --database-config .\database.yml result <execution-uuid> --json
```

Install spreadsheet and columnar readers with `dataris[excel]` and `dataris[columnar]`; the base runtime remains usable without these readers and reports unsupported capabilities.

The AGROVOC pilot completed through this CLI on 2026-12-11: acquisition `903130d6-a250-40fd-b389-9654b2a1a09b` finalized asset `3a9d7bf4-3c32-4b7d-85ab-78644bf66b3d` at 74,261,416 bytes with observed SHA-256 `7d332a5255c267a37ee133f123857fc8f8c16fc61f177ddd193e62d5bfc8c34a`. CLI inspection recorded HTTP 200, `application/zip`, ETag `"b9027997f113cac2d1f9347148c3ee27"`, and Last-Modified `Fri, 04 Dec 2026 07:49:32 GMT`; the asset and location report full-content verification, and the ZIP's single RDF member passed CRC validation. A repeat acquisition `e0b9a2e6-0597-4310-bba7-96cd455551ac` reused that asset and location. These observed response values do not establish a publisher checksum or release identity, and redistribution permission remains unknown.

This historical AGROVOC run is direct-acquisition evidence only. The final acceptance review on 2026-12-12 did not run a new end-to-end public-data pilot through Bronze and publication; M04 web pilot and M05 public-data processing acceptance remain open. Statistics Sweden's [official API terms](https://www.scb.se/en/services/open-data-api/) state that its statistical database data use CC0 and may be redistributed. License evidence alone is not a persisted project authorization or a completed pilot.

For API acquisition, HTTPX is the byte-preserving request boundary. dlt is actively maintained, Apache-2.0 licensed, and supports Python 3.12, with a REST source for endpoint configuration, pagination, authentication, and incremental record loading. Its extract/load workflow normalizes records into destination tables, so it does not directly meet Dataris's requirement to retain original paginated response bytes as finalized assets; it is not an acquisition dependency. Eurostat documents free filtered API queries but states that its database exposes only the latest dataset version without historical versioning. Repeated complete Eurostat queries are snapshots, not incremental extraction; cursor state is appropriate only for an API that explicitly supplies a stable cursor or watermark.

### Public web resource discovery

`dataris web discover` uses Scrapy for bounded link discovery on public or explicitly authorized sites. Every run requires seed URLs and allowed host domains; robots.txt is obeyed by default. `--max-requests` limits scheduled unique URLs; `--max-attempts` independently caps actual downloader attempts, including retries and robots requests. Depth, concurrency, delay, timeouts, retries, redirect hops, and response bytes are bounded. Redirects re-enter the allowed-domain, deduplication, and URL-budget checks. Candidate response bytes are kept in run-owned temporary files. Discovery does not register discovered links as datasets or distributions.

After review, explicitly select one discovered download candidate and provide its registered source, dataset, storage, and optional distribution identities. When Scrapy has the complete response body, Dataris stages those exact bytes without another network request. Candidates without preserved response bytes use bounded direct HTTP retrieval. The acquisition record captures the selected source and optional distribution, response metadata, byte size, SHA-256, and outcome. The existing asset lifecycle verifies and finalizes the staged bytes. For example, add `--database-config`, `--source-id`, `--dataset-id`, `--storage-id`, and `--select-url` to the discovery command below. Candidate temporary files are removed on completion, failure, or interruption.

```powershell
dataris web discover --seed https://example.org/data/ --allowed-domain example.org --max-depth 1 --max-requests 10 --max-attempts 30 --delay 1 --json
```

The source records use official references: [FAO AIMS documents AGROVOC access and language-specific CC BY IGO 3.0 licensing](https://aims.fao.org/standards/agrovoc/access-agrovoc); [Eurostat documents FIGARO tables and their publication context](https://ec.europa.eu/eurostat/en/web/esa-supply-use-input-tables/information-data); [UN Comtrade documents its portal and public API limits](https://comtrade.un.org/en/api-docs); and [CONAB identifies its Brazilian grain harvest service](https://antigo.conab.gov.br/institucional/normativos/politicas-planos-e-cartas/item/download/28551_cd0428d3df1f99eab6b28bd53ae0d765). The AGROVOC Core archive is recorded as a direct distribution based on the FAO download link; its formal release identity, publisher checksum, and redistribution authorization remain unknown.

### Packages and operational delivery

Package construction selects finalized, fully verified assets and registers the validated BagIt/Data Package using its stable fingerprint. The package subject and project are recorded with selected asset IDs, local package location, manifest SHA-256, and validation result. Inspection revalidates the package files against the registered fingerprint.

```powershell
dataris package --database-config .\database.yml build --project-id <project-uuid> --subject .\subject.json --asset-id <asset-uuid> --destination-root .\packages --json
dataris package --database-config .\database.yml inspect <package-uuid> --json
dataris package --database-config .\database.yml validate .\packages\<fingerprint> --json
```

Destinations must appear in the persisted project configuration. Register the destination with its existing `delivery_policy` contract, including `redistribution_decision` (`permitted`, `denied`, or `unknown`), scoped datasets/layers/versions, and authorization and redistribution evidence references. Only an explicit `permitted` decision matching the registered package subject can reach rclone. Unknown and out-of-scope requests are persisted as blocked attempts. A `configuration.rclone_config_env` value may name an environment variable containing the path to an rclone config file; neither the resolved path nor its credentials are stored in destination evidence.

```powershell
dataris delivery --database-config .\database.yml destination --file .\destination.json --json
dataris delivery --database-config .\database.yml publish <package-uuid> <destination-uuid> --subject .\subject.json --json
dataris delivery --database-config .\database.yml show <publication-uuid> --json
```

Set `DATARIS_RCLONE` to the approved rclone executable or install `rclone` on `PATH`. Delivery checks the executable version before transfer. Local archive delivery uses the existing staged, full-SHA-256 readback and manifest-bound completion marker. Publication status and consumer acknowledgement are separate persisted fields; a completed local publication remains `not_requested` until a consumer receipt is recorded. Failed attempts remain attached to the stable publication identity and a retry verifies already-published bytes before recording success. S3 delivery is unavailable until Dataris can enforce an exclusive single-writer boundary; a caller assertion is not accepted as that boundary.

BagIt and Frictionless are runtime dependencies because package construction and validation are operational commands, not test-only capabilities.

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

Use the standard verification entry point from the repository root:

```powershell
uv run --locked --group test python scripts/verify.py offline
uv run --locked --group test python scripts/verify.py integration
uv run --locked --group test python scripts/verify.py full
```

`offline` runs all infrastructure-independent tests. `integration` requires PostgreSQL; it uses `DATARIS_TEST_DSN` when supplied, otherwise it creates a uniquely named disposable PostgreSQL 17 container with an ephemeral port and generated credential, waits up to 90 seconds, injects the DSN only into the test process, and removes only that container. Missing Docker, failed setup, or skipped tests fail the verification command, except for the explicitly identified Windows symlink capability skip in local asset path containment; that mandatory safety behavior must pass on Linux. This exception does not establish Windows junction safety. Ordinary `uv run --locked --group test pytest -q` remains available and continues to skip infrastructure-dependent cases when no DSN is configured. `full` runs lock, Ruff, Pyright, offline coverage, and PostgreSQL integration coverage as separate reports; it deletes stale coverage files first and adds no arbitrary threshold. Coverage includes subprocess execution through coverage.py's subprocess patch. The M03 closeout measured 35% offline, 73% with PostgreSQL integration, and 78% combined. Alembic migration modules remain unmeasured because Alembic executes them in a separate process; migration acceptance is instead demonstrated by PostgreSQL schema comparison, preserved-data upgrades, repeated upgrades, drift checks, single-head verification, and failure/recovery tests. Reports cover measured executable paths only; packaged schema validation and configuration examples do not measure a collector or acquisition workflow.

Pass pytest selectors and options after `--` to focus verification without bypassing its marker and database-safety rules. For example:

```powershell
uv run --locked --group test python scripts/verify.py offline -- tests/test_validation.py::test_reports_safe_actionable_validation_path
uv run --locked --group test python scripts/verify.py integration -- tests/test_registry.py::test_concurrent_verified_registration_creates_one_entity
uv run --locked --group test python scripts/verify.py offline -- -k "path and not cli"
```

For diagnosis, add pytest's native `--durations=20` option after `--`. The offline suites primarily cover pure runtime logic (`tests/test_configuration.py`, `test_execution.py`, `test_validation.py`), contracts and synthetic interoperability (`schemas/`), and filesystem/package components (`tests/test_local_storage.py`, `test_runtime_package.py`). PostgreSQL-marked registry and migration tests exercise persistence, concurrency, rollback, schema evolution, and TLS against real PostgreSQL. There are currently no deterministic live-source, performance, or dedicated security suites; do not add public-network calls to offline regression tests. Use temporary directories for filesystem boundaries and the controlled in-process HTTP servers in regression cases for acquisition protocol behavior.

Reusable callables may use `ExecutionContext` and `operation_boundary` from `dataris.execution` to log operation start, successful completion, or sanitized failure with elapsed monotonic time. The context is explicit correlation metadata, not a persisted execution or provenance record. Callers must place only safe scalar values in its optional metadata; resolved secrets, authorization data, signed URLs, and input payloads must not be logged. The boundary preserves exception propagation. CLI expected failures map to process exit 1; domain outcomes and lifecycle acceptance remain separate.

For cached offline contract verification, run `uv run --offline --locked --group test pytest -q` after installation. `uv --offline` prevents uv from accessing the network; it does not create operating-system network isolation. Tests use local schemas and synthetic data and do not retrieve schemas or call external services. Measure executable first-party coverage, including Python subprocesses, with `uv run --locked --group test coverage run -m pytest -q`, `uv run --locked --group test coverage combine`, then `uv run --locked --group test coverage report`; schemas, tests, and experiments are excluded. Docker and other non-Python process execution is outside code coverage; no threshold is set. Run `uv run --script schemas/experiments/measurement_interoperability.py` for the optional PyArrow and Pint interoperability experiment. Run `uv audit --locked --only-group test` periodically to check the locked test dependencies for published vulnerabilities; `uv audit` is experimental in the installed uv version.

The synthetic SSSOM test currently emits upstream LinkML deprecation and Pandas 4 compatibility warnings. They are retained without suppression. Pint's optional typing limitations do not affect the configured Pyright scope and remain deferred.

## Docker Compose

The production-oriented image is pinned to Python 3.12.13 on Debian Bookworm and contains only runtime dependencies. Build it with `docker compose build dataris`; it runs as the unprivileged `dataris` user and defaults to `dataris --help`. Compose uses PostgreSQL 17.12 with a named persistent volume and a health check; it publishes no database port. The `runtime` profile is one-shot: invoke `docker compose run --rm dataris validate --schema https://dataris.invalid/schemas/project.schema.json --file /var/lib/dataris/project.json` or `docker compose run --rm dataris db check --config /run/config/database.yml`. The database configuration is bind-mounted read-only from `DATARIS_CONFIG_ROOT`; persistent application files use `DATARIS_STORAGE_ROOT`, mounted at `/var/lib/dataris`.

Copy `deploy/database.example.yml` into a local config directory. Generate a short-lived synthetic local CA/server cert into the named certificate volume with `docker compose --profile certificate-init run --rm certificate-init`; this opt-in initializer removes the CA private key after issuance. Then start the optional local PostgreSQL service with `docker compose --profile local-database up -d postgres`. The config example uses `verify-full` and `/run/certificates/ca.crt`. For an external PostgreSQL instance, set `host` and `sslrootcert` in the mounted YAML to match its DNS name and trusted CA, and mount a deployment-managed certificate volume at `/run/certificates`. Supply `DATARIS_POSTGRES_PASSWORD` through the process environment or a local ignored `.env` file. Never put real secrets in the tracked example. Compose injects this value into one-shot Dataris containers; avoid printing rendered Compose configuration in shared logs.

Run schema changes only when explicitly requested with `docker compose run --rm --entrypoint /opt/dataris/bin/alembic dataris -c /opt/dataris/lib/python3.12/site-packages/dataris/migrations/alembic.ini upgrade head`. Repeat `upgrade head` and use `alembic check` for idempotency and drift verification. Do not remove the named database volume for routine cleanup; `docker compose down` preserves it.
