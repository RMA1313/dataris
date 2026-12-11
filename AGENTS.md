# Engineering Rules

These rules apply to contributors and coding agents. Agents may make routine implementation and administrative decisions autonomously; production execution must not depend on an agent.

## Required approach

- Prefer working vertical slices over speculative horizontal completeness. Implement the smallest complete solution for current requirements, prioritize real data workflows over development tooling, and defer advanced capabilities until operational needs demonstrate them.
- Reuse existing tools and libraries before building infrastructure. Inspect required contracts and integration boundaries before implementation; avoid repeated foundation audits, unrelated refactoring, unnecessary documentation, and task-management artifacts.
- Names describe domain concepts, responsibilities, and behavior. Never name files, directories, modules, classes, functions, variables, fixtures, or configuration keys after development phases, milestones, task numbers, or implementation sequence. Keep task identifiers only in project-management records and relevant historical references; established lifecycle identifiers remain valid domain values.
- Apply meaningful naming, SRP, DRY, KISS, YAGNI, separation of concerns, explicit dependencies, and appropriate type annotations. Prefer small, cohesive, testable functions and modules. Avoid unnecessary abstractions, generic utility dumping grounds, duplicate logic, hidden mutable state, import-time side effects, and unexplained magic values. Comments explain intent and non-obvious decisions.
- Prefer standard tooling over custom lint, format, or test frameworks. Keep documentation concise and authoritative. Never report duplicate, trivial, or unexecuted checks as meaningful verification.

- Investigate existing standards and maintained tools before designing custom contracts. Prefer adoption, adaptation, and minimal extension; reuse official schemas, vocabularies, validators, and native format capabilities where suitable. Keep one authoritative definition per contract and avoid manually maintaining equivalent JSON Schemas, Python models, and validators. Separate structural validation from semantic and operational enforcement. Before adopting dependencies, verify official specifications, versions, licensing, maintenance, compatibility, and practical limitations. Introduce custom contracts only for demonstrated gaps.
- Reuse maintained libraries and official integrations before writing custom code. Do not build orchestration, storage engines, crawler frameworks, transfer engines, or dashboards.
- Keep collectors reusable, incremental, idempotent, reproducible, and independent of Airflow and project-specific logic. Separate acquisition from processing and delivery.
- Preserve original source content and record explicit, portable provenance. Never silently overwrite preserved inputs.
- Make data the primary output; keep storage locations configurable and independent of lifecycle stage, source, and project.
- Treat execution success, data quality, readiness, requirement coverage, licensing, and delivery authorization as separate outcomes.
- Add dependencies, services, abstractions, and documentation only to support an active, justified requirement. Do not add empty modules or speculative implementations.
- Keep each decision or contract authoritative in one location. Do not copy policy between documents.
- Historical migrations must be deterministic and self-contained; schema operations must not derive from mutable current application metadata or future domain models. Production-applied migrations remain immutable unless an explicitly authorized compatibility strategy requires otherwise. Unpublished development revisions may be corrected before deployment.
- Do not let routine administrative issues, missing task IDs, or minor documentation inconsistencies block authorized engineering work.
- Do not silently change material architectural decisions or approved roadmap boundaries.
- Do not require repeated approval for routine engineering decisions.
- Restrict destructive operations to explicitly authorized targets or resources demonstrably owned by the current execution. Naming conventions alone do not establish ownership. Never perform broad cleanup to resolve isolated failures.

## Security

- Never commit credentials, tokens, private keys, or secret-bearing configuration. Use environment injection or an approved secret store; provide only safe examples.
- Limit access to protected data and log metadata rather than sensitive payloads or secrets. Keep production data out of fixtures, examples, and test output.
- Treat delivery destinations and credentials as project-controlled configuration. Verify destination ownership and delivery authorization before writing; do not infer authorization from technical access.

## Development and acceptance

- Use `uv` for Python environment and dependency management, pytest for tests, Ruff for linting/formatting, and GitLab CI/CD when implementation is introduced. Pin supported tool and runtime constraints in project configuration at that time.
- Choose verification by impact. **FAST**: focused lint, type checks, and relevant unit tests for small changes. **STANDARD**: affected unit and integration tests for feature work; actual PostgreSQL tests remain mandatory for database-dependent behavior, and verify migrations when persistence changes. **FULL**: complete verification at milestone closeout, architectural changes, or changes to critical shared infrastructure.
- Keep local checks reproducible through the `test` dependency group: `uv lock --check`, `uv run --locked --group test pytest -q`, `uv run --locked --group test ruff check .`, `uv run --locked --group test ruff format --check .`, and `uv run --locked --group test pyright`. Coverage uses coverage.py with pytest: run `uv run --locked --group test coverage run -m pytest -q` and `uv run --locked --group test coverage report`; report executable first-party code separately from schema and fixture validation, and do not impose a threshold without evidence. Type-check first-party modules in configured scope; do not extend policy to vendored or poorly typed third-party code without justification.
- Determine required contracts, dependencies, and integration paths before implementation. Use `python scripts/verify.py offline`, `python scripts/verify.py integration`, or `python scripts/verify.py full` according to impact; database-dependent changes use the standardized entry point. Run static checks before expensive integration tests. During debugging, reproduce failures with the narrowest relevant test and expand verification after focused checks pass. Do not rerun unrelated TLS, packaging, migration, or cross-platform checks after every minor correction, or repeat the full suite for documentation-only or unrelated static changes.
- Required integration tests must execute successfully before task acceptance. Test real entry points through their persistence boundaries. Historical migrations must remain deterministic and self-contained.
- Recurring defects require root-cause correction and regression coverage. Do not report partially implemented capabilities as complete.
- Add focused tests for changed behavior, including incremental boundaries, idempotency, failure handling, and provenance where applicable. Tests must use synthetic or explicitly approved data.
- For changes to PostgreSQL persistence, migrations, registry operations, or transaction behavior, actual PostgreSQL integration tests are mandatory before completion. If `DATARIS_TEST_DSN` is unavailable, use the established isolated disposable database workflow when Docker is available. Skipped infrastructure tests are not acceptance evidence.
- Preserve all meaningful regression tests. Do not hide failures, weaken safety assertions, or treat missing mandatory infrastructure as successful verification. Missing PostgreSQL, setup failures, and unexpected skips fail acceptance. A specifically identified platform-capability limitation may be skipped only when the verification workflow names that exact test limitation and its mandatory safety behavior passes in a supported alternative environment. Do not permit skips globally; evidence on one platform does not establish different platform semantics (for example, Linux symlinks do not establish Windows junction safety).
- Prefer Linux as the primary development and integration environment where practical. Run Windows-specific compatibility tests for affected filesystem or runtime behavior; platform-specific tests need not all execute on every operating system. Keep test provisioning simple and bounded, reuse existing verification infrastructure, and use clear test progress output where practical.
- Implementation tasks require bounded verification with real data when applicable, using approved data.
- Justify new dependencies against actual requirements; check official documentation, ecosystem compatibility, maintenance, and licensing before adoption.
- Document public interfaces, configuration, operational behavior, and known limitations where they are introduced. Keep documentation concise and update the authoritative document when a decision changes.
- A change is acceptable when its intended behavior and evidence are reviewable, required checks pass, secrets and protected data are absent, and its scope does not prematurely implement future work.
- For data products, record enough portable evidence to identify inputs, code/configuration version, execution, and outputs. Do not equate a successful run with quality acceptance or release authorization.
