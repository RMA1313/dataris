# Roadmap

## Task status

Use one status per task: `not started`, `in progress`, `blocked`, or `done`. Update status here when work begins or its state changes. A blocked task records the specific external dependency or decision needed. Keep details in the task's eventual change or review; this file is the status authority.

## Milestones

Milestones represent logical scope and dependencies, not rigid sequential execution. Start CI, security, testing, and operational safeguards early. Prioritize the first end-to-end acquisition, Bronze, and S3 delivery path. Keep the planning horizon to four months, with minimum infrastructure development and continuous source onboarding and delivery from the earliest practical point.

| Milestone | Outcome | Status |
| --- | --- | --- |
| M00 | Engineering Foundation | done |
| M01 | Repository & Runtime | done |
| M02 | Source & Dataset Registry | done |
| M03 | Storage & Asset Management | done |
| M04 | Acquisition Toolkit | in progress |
| M05 | Bronze Pipeline | not started |
| M06 | Continuous Delivery | not started |
| M07 | Airflow Integration | not started |
| M08 | Agent Development & CI/CD | not started |
| M09 | Representative Source Pilots | not started |
| M10 | Scale & Continuous Onboarding | not started |
| M11 | Silver Engineering | not started |
| M12 | Gold Engineering | not started |
| M13 | Operational Hardening | not started |

Milestone outcomes after M00 are planning-level scope boundaries, not approval to implement future systems early. Refine tasks when a milestone becomes active.

## M01 — Repository & Runtime

| Task | Outcome | Status |
| --- | --- | --- |
| M01-T01 | Python Runtime & Packaging | done |
| M01-T02 | Configuration & Secrets | done |
| M01-T03 | Runtime Contract Validation | done |
| M01-T04 | Logging & Execution Boundary | done |
| M01-T05 | PostgreSQL Connectivity | done |
| M01-T06 | Migration Infrastructure | done |
| M01-T07 | Development & Deployment Environment | done |
| M01-T08 | Runtime Integration & Verification | done |

M01 closeout verified the Windows CPython 3.12 runtime with all 164 tests passing, including PostgreSQL integration cases, and retained an offline suite of 158 passes with six expected infrastructure skips. The installed wheel ran outside the repository on Windows; the locked runtime image ran on Debian Linux. Compose checks covered an external TLS PostgreSQL endpoint, explicit migrations, one-shot execution, and named-volume persistence. A native Linux host was unavailable; Linux runtime verification used the container image.

## M02 — Source & Dataset Registry

| Task | Outcome | Status |
| --- | --- | --- |
| T01 | Core Registry Persistence | done |
| T02 | Dataset Versions & Distributions | done |
| T03 | Identity Resolution & Deduplication | done |
| T04 | Project Association & Configuration Reconciliation | done |
| T05 | Registry CLI, Real Source Registration & Integration | done |

Asset management, acquisition, profiling, delivery, and orchestration remain in their existing milestones.

M02-T02 closeout completes the release, snapshot, and distribution registry with canonical UUID identity, verified external identifiers, cross-dataset foreign keys, release supersession, append-only historical observations, and mutable distribution endpoints. Revision 0002 now declares its historical core tables explicitly; unpublished dataset version structures are consolidated in revision 0003. PostgreSQL 17 migration, drift, concurrency, rollback, and TLS integration checks pass.

M02-T03 completes read-only canonical/verified-identifier resolution with explicit exact, candidate, none, and conflict outcomes. Descriptive suggestions are bounded and never merge records; registration rejects verified identifiers assigned to another identity and does not replace canonical UUIDs. PostgreSQL 17 identity, concurrency, rollback, migration upgrade, and metadata drift checks pass; integration-enabled suite: 174 passed. Offline suite: 160 passed, 14 expected infrastructure skips.

M02-T04 completes project-isolated configuration and source/dataset associations with read-only reconciliation previews and transactional application. PostgreSQL 17 verified empty-to-head and 0003-to-0004 upgrades with preserved data, repeated upgrades, single head, metadata drift, migration constraints, project isolation, concurrent idempotency, stale-preview revalidation, rollback, and secret-safe diagnostics. Integration and coverage suite: 178 passed; offline suite: 159 passed with 19 expected infrastructure skips. No dependencies added.

M02-T05 completes validated multi-entity registry bundles, read-only plans, transactional and idempotent apply, bounded list/show/resolve commands, and verified source registration for FAO AGROVOC, Eurostat FIGARO, UN Comtrade, and CONAB historical grains. The standardized verification entry point passed 163 offline tests and 21 PostgreSQL 17 integration tests with no mandatory skips. Migration checks cover empty-to-head and previous-revision upgrades with preserved data, repeated upgrades, one head, metadata drift, deterministic historical revisions, and transactional failure recovery. CLI subprocess verification covers actual persistence, shared datasets, unresolved references, identifier conflicts, rollback, secret-safe diagnostics, and repeated apply. All publisher versions, access conditions, and redistribution permissions remain unknown where the cited official portal evidence does not establish them; portal references remain distinct from downloadable distributions. No dependencies were added. M02 is complete; M03 has started.

## M03 — Storage & Asset Management

| Task | Outcome | Status |
| --- | --- | --- |
| T01 | Asset Registry & Storage Roots | done |
| T02 | Local Storage & Integrity | done |
| T03 | Asset Lifecycle & Finalization | done |
| T04 | Asset Reuse & Reconciliation | done |
| T05 | Storage CLI & Real Asset Pilot | done |

T01 adds canonical asset, storage-root, and location persistence with portable relative paths, integrity metadata, dataset/version constraints, and explicit distribution association. PostgreSQL 17 integration verifies idempotency, concurrent registration, rollback, migration preservation, and metadata drift. Filesystem access, content hashing, and physical changes remain outside this task.

T02 adds contained local path resolution, bounded streaming SHA-256 inspection, observable mutation checks, and location-scoped integrity evidence persisted after reference revalidation. Expected metadata remains preserved. Filesystem race limitations are documented. Full verification covers offline and PostgreSQL integration suites; no dependencies or migrations were added.

M03-T03 completes exclusive same-filesystem asset publication, verified recovery after database failure, idempotent operation-owned staging cleanup, and concurrent finalization. Focused Windows PostgreSQL verification passed (34 tests) with the explicitly identified symlink capability limitation; the previous Linux PostgreSQL symlink containment and concurrent finalization checks passed. Linux symlink results do not establish Windows junction safety. No dependencies were added.

M03-T04 completes finalized asset lookup by canonical identity and observed SHA-256, preserving distinct logical identities for identical content; read-only location reconciliation with explicit metadata application; and additional verified locations. Missing-file assessments preserve `ENOENT` so reconciliation reports missing paths correctly. M03-T05 completes JSON storage CLI operations and a bounded pilot using a temporary copy of the synthetic observations fixture; the source fixture remains unchanged. FULL verification passed: 179 offline tests and 36 PostgreSQL tests passed, with one Windows symlink-capability skip in each suite. Lock, Ruff, format, and Pyright checks passed. Coverage measured 35% offline, 73% with PostgreSQL integration, and 78% combined. No dependencies or migrations were added; M03 is complete.

## M04 — Acquisition Toolkit

| Task | Outcome | Status |
| --- | --- | --- |
| T01 | Direct File Acquisition | done |
| T02 | API & Incremental Acquisition | done |
| T03 | Web Acquisition | in progress |

M04-T01 completes direct HTTP(S) file acquisition from registered distributions into registered local storage, with streaming, bounded retries/timeouts, checksum and size validation, sanitized attempt provenance, verified reuse, and existing atomic asset finalization. The acquisition record is in revision `0006_direct_acquisition`; accepted revision `0005_assets_storage` remains unchanged. PostgreSQL 17 checks pass for upgrade to 0005, upgrade to head, repeated upgrades, single-head state, preserved data, and metadata drift. Focused local-server coverage passes for streaming, interrupted response restart, transient retry, HTTP failure, checksum/size mismatches, streaming size limits, verified reuse, and failed attempts without false finalization. HTTPX 0.29.0 is locked with `Requires-Python >=3.10`; the Python 3.12 environment, lock check, scoped Ruff/format, and Pyright checks pass. Four affected PostgreSQL nodes passed; storage tests passed (11 passed, one Windows symlink-capability skip).

The AGROVOC Core pilot ran through `storage acquire` on 2026-12-11. Acquisition `903130d6-a250-40fd-b389-9654b2a1a09b` produced finalized, fully verified asset `3a9d7bf4-3c32-4b7d-85ab-78644bf66b3d`, 74,261,416 bytes, observed SHA-256 `7d332a5255c267a37ee133f123857fc8f8c16fc61f177ddd193e62d5bfc8c34a`; CLI provenance records HTTP 200, ZIP media type, ETag, Last-Modified, and the registered FAO source/distribution/storage IDs. The archive's single RDF member passed ZIP CRC validation. Repeat acquisition `e0b9a2e6-0597-4310-bba7-96cd455551ac` reused the same verified asset and location. Publisher release identity, publisher checksum, and redistribution permission remain unknown. API and incremental acquisition remain the next task.

M04-T02 completes HTTPX response-page acquisition with page/size limits, retries, response-byte preservation, snapshot repetition, provenance retrieval, and incremental checkpointing. Ruff and formatting findings in the affected API code/tests are resolved. Pyright passes for the affected API implementation; the full-project Pyright run also reports unrelated findings in the concurrently edited `src/dataris/quality.py`. PostgreSQL verification passed both API acquisition/checkpoint regression nodes, including concurrent checkpoint mutation and transactional rollback. The pre-recorded Eurostat pilot evidence remains authoritative and was not repeated. Pagination-cap verification exposed and fixed a stale next-link flag; the failing PostgreSQL node passed after correction. M04-T02 is done.

M04-T03 implements Scrapy 2.14.1 (BSD-3-Clause, Python >=3.10) static discovery for links and downloadable candidates, robots policy, same-scope redirects, retries, depth, concurrency, response-size bounds, metadata, candidate-byte preservation in temporary files, and CLI discovery. The process boundary is required because Twisted reactors are not restartable; invoke the API from an importable application entry point (the CLI is supported; stdin/notebooks are not). Discovery correctly avoids canonical dataset, distribution, and asset registration. T03 remains in progress: selected candidate bytes are not yet finalized through an acquisition record. The correct registered-distribution workflow is documented, but a working handoff that preserves candidate identity and bytes through existing direct acquisition remains outstanding.

The bounded public crawl pilot used the public `datasets/covid-19` CSV on GitHub Raw with robots enabled, depth 0, 12 maximum processed responses, concurrency 1, 1-second delay, one retry, 15-second timeout, and a 10 MB response cap. It completed in 2 HTTP requests (robots.txt and seed), with HTTP 200, `text/plain; charset=utf-8`, 5,512,931 collected response bytes, and candidate classification `download`. Independent HTTP retrieval observed SHA-256 `fbd1738729a2ebac655e08fcd9562b5cf71573a8b9c03f809c2cf2c53faf047f`. This was discovery evidence only; no registered distribution, finalized asset, or registry provenance record was created. The CLI reports candidate response metadata; exact response bytes reside in a run-owned temporary file and are removed after output. A GOV.UK statistics page crawl stayed within five requests and returned three HTTP 200 pages but no direct data candidates in that narrow scope; it was not treated as a successful asset pilot.

Focused web local-server tests pass (4): relative links, scope, deduplication, depth/request bounds, redirects, 404s, downloadable-resource classification, exact response bytes, and candidate cleanup. API PostgreSQL integration passes (2). Full offline suite currently has 196 passes and two failures in uncommitted metadata/quality work: missing required quality assessment scope and sampled uniqueness scope incorrectly marked unknown. No changes were made to that concurrent work. Web acquisition remains in progress; M04 final integration/closeout is deferred.

## M00 — Engineering Foundation

| Task | Outcome | Status |
| --- | --- | --- |
| M00-T01 | Establish project architecture and engineering rules | done |
| M00-T02 | Define canonical identity and domain model | done |
| M00-T03 | Define source, collector, and project contracts | done |
| M00-T04 | Define dataset lifecycle and acceptance contract | done |
| M00-T05 | Define storage, asset, and integrity contract | done |
| M00-T06 | Define acquisition and incremental contract | done |
| M00-T07 | Define metadata and documentation contract | done |
| M00-T08 | Define structural and format contract | done |
| M00-T09 | Define temporal, spatial, and measurement contract | done |
| M00-T10 | Define semantic, language, and reference contract | done |
| M00-T11 | Define quality and evidence contract | done |
| M00-T12 | Define provenance and processing identity | done |
| M00-T13 | Define delivery and publication contract | done |
| M00-T14 | Define execution and operational contract | done |
| M00-T15 | Integrate contracts and verify the baseline | done |

M00-T15 closeout verifies the coherent synthetic acquisition-to-delivery chain, project-isolated fitness and authorization, package/manifest fixity, pinned offline OpenLineage 2.0.2 validation, representative schema compatibility behavior, and the regression baseline. The current locked suite passes (119 tests); Ruff, Pyright, coverage, the measurement interoperability experiment, lock check, and diff checks pass. OpenLineage remains an exchange format; runtime emission, production acquisition/delivery, databases, and orchestration are deferred to their planned runtime work.
