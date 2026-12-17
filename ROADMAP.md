# Roadmap

## R02 — Canonical single-Compose deployment (done)

Root `compose.yaml` now defines the permanent project `dataris`, including the production-built frontend, API, registry PostgreSQL, Keycloak, and Airflow API, scheduler, DAG processor, and metadata PostgreSQL. The retained registry, certificate, Keycloak, and Airflow metadata volumes and external storage/configuration/log roots were reused; no populated database or managed data was copied or recreated. The obsolete duplicate `airflow/compose.yaml` was removed. The stale `dataris_postgres-data` and other unselected volumes remain untouched.

On 2026-12-15, all eight canonical services reached healthy status on Windows Docker Desktop. Setup was repeated; stored credential/realm/password-file hashes remained unchanged and registry identity/count baselines remained intact. A controlled stop/start preserved authenticated Keycloak identity and workspace access. The existing browser acceptance journey passed after restart, and a deep catalog bookmark returned successfully after refresh; a registered permitted asset preview remained available. Airflow history remained accessible. The M13-B recovery set was inspected: all 266 listed file checksums matched; its notes document the quiesced databases, Airflow metadata/logs, and managed storage. No native Linux host was available for live acceptance; portable Compose configuration was validated, but Linux startup is not claimed. Current loopback URL is `http://127.0.0.1:8088/`. The public production profile remains unconfigured; local Keycloak uses `start-dev`.

M15 remains done. M16 implementation work already present in the working tree is preserved and was not continued under R02.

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
| M04 | Acquisition Toolkit | done |
| M05 | Bronze Pipeline | done |
| M06 | Continuous Delivery | done |
| M07 | Airflow Integration | done |
| M08 | Agent Development & CI/CD | done |
| M09 | Representative Source Pilots | done |
| M10 | Scale & Continuous Onboarding | done |
| M11 | Silver Engineering | done |
| M12 | Gold Engineering | done |
| M13 | Operational Hardening | done |
| M14 | Platform Foundation | in progress |
| M15 | Data Catalog | done |
| M16 | Data Acquisition | planned |
| M17 | Engineering Studio | planned |
| M18 | Quality and Data Products | planned |
| M19 | Data Intelligence and Lineage | planned |
| M20 | Operations Center | planned |
| M21 | Team Collaboration | planned |
| M22 | Data Governance | planned |
| M23 | AI Engineering Assistant | deferred |
| M24 | Platform Stabilization | planned |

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
| T03 | Web Acquisition | done |

M04-T01 completes direct HTTP(S) file acquisition from registered distributions into registered local storage, with streaming, bounded retries/timeouts, checksum and size validation, sanitized attempt provenance, verified reuse, and existing atomic asset finalization. The acquisition record is in revision `0006_direct_acquisition`; accepted revision `0005_assets_storage` remains unchanged. PostgreSQL 17 checks pass for upgrade to 0005, upgrade to head, repeated upgrades, single-head state, preserved data, and metadata drift. Focused local-server coverage passes for streaming, interrupted response restart, transient retry, HTTP failure, checksum/size mismatches, streaming size limits, verified reuse, and failed attempts without false finalization. HTTPX 0.29.0 is locked with `Requires-Python >=3.10`; the Python 3.12 environment, lock check, scoped Ruff/format, and Pyright checks pass. Four affected PostgreSQL nodes passed; storage tests passed (11 passed, one Windows symlink-capability skip).

The AGROVOC Core pilot ran through `storage acquire` on 2026-12-11. Acquisition `903130d6-a250-40fd-b389-9654b2a1a09b` produced finalized, fully verified asset `3a9d7bf4-3c32-4b7d-85ab-78644bf66b3d`, 74,261,416 bytes, observed SHA-256 `7d332a5255c267a37ee133f123857fc8f8c16fc61f177ddd193e62d5bfc8c34a`; CLI provenance records HTTP 200, ZIP media type, ETag, Last-Modified, and the registered FAO source/distribution/storage IDs. The archive's single RDF member passed ZIP CRC validation. Repeat acquisition `e0b9a2e6-0597-4310-bba7-96cd455551ac` reused the same verified asset and location. Publisher release identity, publisher checksum, and redistribution permission remain unknown. API and incremental acquisition remain the next task.

M04-T02 completes HTTPX response-page acquisition with page/size limits, retries, response-byte preservation, snapshot repetition, provenance retrieval, and incremental checkpointing. Ruff and formatting findings in the affected API code/tests are resolved. Pyright passes for the affected API implementation; the full-project Pyright run also reports unrelated findings in the concurrently edited `src/dataris/quality.py`. PostgreSQL verification passed both API acquisition/checkpoint regression nodes, including concurrent checkpoint mutation and transactional rollback. The pre-recorded Eurostat pilot evidence remains authoritative and was not repeated. Pagination-cap verification exposed and fixed a stale next-link flag; the failing PostgreSQL node passed after correction. M04-T02 is done.

M04-T03 implements Scrapy 2.14.1 static discovery for links and downloadable candidates without registering discovered links as canonical datasets or distributions. The process boundary is required because Twisted reactors are not restartable. Candidate response files remain operation-owned and are cleaned after CLI review or after the selected bytes are handed off. T03 handoff is implemented: the CLI accepts one explicit candidate URL and registered source, dataset, storage, and optional distribution identities. Exact Scrapy response bytes are reused when present; otherwise direct HTTP retrieval uses bounded retries, redirect-hop checks, host restrictions, HTTPS downgrade protection, and a byte limit. Both paths use the existing acquisition record, staging, asset registration, integrity verification, and finalization lifecycle. Distribution linking is explicit and dataset/source checked. Downloader middleware counts actual attempts, including Scrapy retries and robots traffic; processed URL limits remain separate. Redirect requests re-enter URL deduplication and request limits. Focused local discovery tests pass (5), and the candidate byte handoff/finalization PostgreSQL regression passes within the direct acquisition suite. Changed-file Ruff and Pyright pass. CLI cancellation and failure paths clean operation-owned crawl and storage staging files. No browser dependency or additional acquisition framework was introduced.

The previously recorded GitHub Raw `datasets/covid-19` crawl remains discovery-only evidence: 2 observed HTTP requests, 5,512,931 collected bytes, and independent SHA-256 `fbd1738729a2ebac655e08fcd9562b5cf71573a8b9c03f809c2cf2c53faf047f`; it did not produce a registered asset. The synthetic PostgreSQL candidate handoff test uses exact source response bytes, records zero additional HTTP requests, and verifies finalized asset integrity and acquisition provenance. It is separate from the completed SCB operational pilot below.

Focused regressions: web discovery 5 passed; direct acquisition and API PostgreSQL checks passed, including exact-byte candidate handoff and media-type-based CSV filename preservation. The retained operational pilot completed on 2026-12-12 using Statistics Sweden table tab638. Registration initially failed because the distribution URL contained query values, which the registry rejects; the sanitized project CLI also rejected a project destination `authorization_ref`. The bundle was corrected to use the query-free API endpoint and truthful PC-Axis distribution metadata, and the project destination reference now leaves authorization in its delivery policy. Host-side CLI execution additionally failed because its configured PostgreSQL hostname and CA path are container-only; execution resumed in the existing compose network without changing its PostgreSQL volume.

SCB publisher `22c3c313-6fbf-4b1a-a7e5-21c270f05114`, source `a6dbc7a0-98f5-48ab-a696-fedee81f0369`, dataset `73fe69e6-5e84-46da-9cb1-d062f3bdc9a0`, distribution `f5aa1c45-2374-4bd1-8a03-037517781aa0`, and project `48e80842-ea9e-4a16-be18-aca7a4088df1` were registered and retrieved. Preserved-data root `324e22eb-774b-4cba-99e2-a35bde1ff13c` and evidence root `277241f7-17fa-478a-ba8f-181e88ef87e7` were registered and retrieved. Destination `1bf239c2-47b0-4a35-af64-df59562279ef` and permitted policy `f9e9042c-c00d-41a1-acec-89dd9989e6db` were retrieved with the project/dataset/version/layer scope and SCB CC0 evidence. SCB's official terms state that its statistical database data uses CC0 and may be disseminated ([terms](https://www.scb.se/en/services/open-data-api/)).

The supported API acquisition fetched the clean endpoint using GET parameters `lang=en` and `outputFormat=csv`; SCB returned HTTP 200 and `text/csv`. Acquisition `6f5d2767-a90e-4828-b559-568adc1820c1` finalized original asset `16bf3f8e-2cfe-47a0-af16-ab1ec73c7fc6`, 5,521 bytes, SHA-256 `f0e500fcf81d0d18d871089ca81dca8c761eb566d36eeaeee6697df92b67c251`; location `2cc3e776-79c7-4ecc-8c5a-4984e203a92c` passed a full integrity verification. API acquisition records the source and dataset; its current contract does not associate a distribution ID.

The real Bronze execution `b801f00a-030e-4a68-8f6a-deda83c98f57` succeeded on the finalized SCB asset with source integrity pass. Its registered evidence asset `f2c7f44a-0c49-47b5-8d7f-9d953ae555e2` is 8,212 bytes with SHA-256 `5a3119bf37b98b39c4e8de22627087329e36cdcfb9d3869fd3e4c778d78d7238`, at evidence location `ba2ae953-79ef-4388-9d52-b9a92c498425`. The retrieved run reports complete CSV discovery and profiling; its configured `Region` quality rule was not applicable because the current header heuristic treated the SCB code-and-year header as data, so quality outcome is partial/unknown. No quality acceptance is claimed. A focused PostgreSQL regression now verifies that API `text/csv` responses receive a `.csv` asset filename; the node passed (1 passed), and affected Ruff, formatting, and Pyright passed.

Package `f2455a77-9f94-5412-b59d-e930917f51bc` has fingerprint `4d50d4b209bcf13198cd06d6ef488d2b04cdfabc1b67b30cb35f5e165589e319`, manifest SHA-256 `c2cbfbd46ff3e44a76d04bf1fc8465937057a2662448fd5842f1db941f983d3c`, and validates two resources. Native rclone v1.76.1 published it under publication `05eb8fe4-b72c-56ca-87fd-9fab8cb240ac` (attempt `92b3ac3b-ee0d-4bf7-b113-c777a054ca88`), outcome `succeeded`, full SHA-256 readback, integrity verified. Independent native `rclone check --download --one-way` passed. The persisted delivery retrieval reports complete; consumer acknowledgement remains `not_requested`. Package payload and published bytes match: source CSV 5,521 bytes, SHA-256 `f0e500fcf81d0d18d871089ca81dca8c761eb566d36eeaeee6697df92b67c251`; Bronze evidence JSON 8,212 bytes, SHA-256 `5a3119bf37b98b39c4e8de22627087329e36cdcfb9d3869fd3e4c778d78d7238`. The published completion marker is 1,095 bytes, SHA-256 `0360783e6d1b69759ef0ee758db9510683f84e977fa1e0a65c39c042a49e30f4`. M04 and M05 are complete; Airflow remains not started.

## M06 — Continuous Delivery

M06 integrates the existing BagIt/Data Package builder and local publication lifecycle with PostgreSQL revision `0009_operational_delivery`. Packages are registered by stable fingerprint with project, subject, selected asset IDs, package location, manifest SHA-256, and validation result. Package inspection revalidates payload bytes and package identity. Persisted delivery destinations require a project-scoped policy and explicit redistribution decision. Only `permitted` decisions with matching project, destination, subject scope, authorization and evidence references can start external transfer; `unknown`, `denied`, and out-of-scope attempts are persisted as blocked. Credentials remain in environment-injected rclone config paths. Stable publication records separate delivery state from consumer acknowledgement; attempts preserve failure and recovery evidence. Local publication uses staged writes, full SHA-256 verification and manifest-bound completion markers. S3 remains unavailable because the runtime cannot establish an exclusive writer boundary.

The operational CLI exposes `package build`, `package inspect`, `package validate`, and `delivery destination`, `delivery publish`, and `delivery show`; attempt history is included in publication retrieval. BagIt 1.9.0 and Frictionless 5.21.0 are runtime dependencies. Native rclone v1.76.1 was executed in the synthetic PostgreSQL pilot. It verified two files (21 and 10 bytes; SHA-256 `25530963d0da61ec8df320d83f486aa286a274e5b779d80bad22650852922b55` and `e5ca79b6b617dd0eee9ff6c2c47f9da4bb55843a31dfb96df417bbadeb86f254`) under manifest SHA-256 `3c3d15db556ad7dcef71fbdb66b60ede046621da66f90a3668a3279554daf245`. Package `ea81b0f0-6358-564d-b538-b2b81f8a5f5a` has fingerprint `df91229669da9c1df380bf9fcb995f78fa06e7f0bff75ad870c0dc222b29d5da`; successful publication `1f163e27-e6f7-5cab-9800-68276005ada5` completed, repeated verified reuse returned `no_change`, and denied authorization was blocked before transfer. Recovery attempts were recorded as failed `bf7b5443-cd88-4053-8f50-1f0b029859b8`, succeeded `89b490bb-5c52-42b2-95e1-007d79701f80`, and no-change `57fbef0d-e50b-47d7-a3a2-e58315f48a50`; acknowledgement remains `not_requested`. The pilot used synthetic registered data and cleaned its temporary records and files afterward. Bronze processing was not applicable to the finalized source assets used by this journey.

Focused package, policy, recovery, CLI and native rclone PostgreSQL checks pass. On 2026-12-12, the three direct native-rclone regression nodes passed with official rclone v1.76.1 (Windows amd64 archive SHA-256 matched the publisher's `SHA256SUMS`); the PostgreSQL CLI publication node also passed. FULL verification passed lock, Ruff, formatting, Pyright, 215 offline tests, and 52 PostgreSQL tests. Each pytest phase had one explicitly supported Windows symlink-capability skip. Combined executable-code coverage was 76.6% statements and 63.8% branches. M06 is complete for the local publication lifecycle. Consumer acknowledgement remains `not_requested`; no S3 compatibility claim is made.

### Final acceptance evidence (2026-12-12)

The previously reported 267 passes and two skips are historical FULL evidence: 215 offline plus 52 PostgreSQL tests. That count was reproduced at current HEAD `c86147a` with the same supported Windows symlink limitations. A bare pytest run without `DATARIS_TEST_DSN` can skip PostgreSQL-marked tests; `scripts/verify.py full` provisions an owned PostgreSQL 17 container and treats unexpected skips as failures. The retained SCB operational pilot above completed after that historical acceptance review; it used the existing pilot PostgreSQL volume and managed storage. No Airflow work was started.


## M07 — Operational Airflow Orchestration

| Task | Outcome | Status |
| --- | --- | --- |
| T01 | Isolated Airflow deployment and configuration | done |
| T02 | Reusable registered-dataset DAG | done |
| T03 | Operational execution, recovery, and acceptance evidence | done |

Apache Airflow 3.4.0 on Python 3.12 runs with LocalExecutor. The Compose deployment uses a separate PostgreSQL 17 metadata service and persistent volume, joins the retained pilot network, and mounts the existing pilot certificate and storage resources. The Dataris runtime dependencies remain isolated in the Airflow image's private virtual environment. No Celery, Redis, Kubernetes, distributed workers, or additional observability services were added. The deployment uses a one-slot `dataris_io` pool, one active DAG run, task timeout 1800 seconds, two retries with 60-second delay, loopback API binding, and manual scheduling by default.

The reusable `dataris_registered_dataset` DAG resolves or acquires an asset, verifies integrity, processes Bronze data, blocks packaging unless execution succeeded and every configured quality result is explicitly passing, constructs/validates a package, delegates authorization and publication to Dataris, and retrieves the persisted publication. Delivery-only runs inspect a registered package and skip acquisition and processing. Airflow transports only identifiers and small status metadata in XCom. Dataris remains authoritative for evidence, integrity, quality, policy, and publication. This does not claim exactly-once execution.

The retained SCB CSV exposed a generic explicit-header configuration gap: the processing wrapper did not forward its discovery section. `bronze-processing.schema.json` and the wrapper now accept/pass generic discovery options. With `header: true`, the observed `Region` field was evaluated across 290 records and its required-field quality assessment passed. The schema and rule remain configuration-driven; technical execution and quality acceptance remain separate outcomes.

Actual run `manual__m07_operational_1` completed successfully. It reused asset `16bf3f8e-2cfe-47a0-af16-ab1ec73c7fc6`, recorded processing execution `9866a86a-1261-471f-88ba-4938330b0d8e` and evidence asset `117df628-4223-4436-9a82-1e162eae2975`, built package `e48b516a-162a-525b-8137-d10e18f28008` (fingerprint `3dd734e4a09695a01c62fa8aa7ada176c75765d3673c9ca015c59bc69b4f12d1`), and retrieved complete publication `f4c44feb-32f4-5e10-84ee-e88c829c9e46`. Package validation and full publication readback integrity verification passed. The authorization recovery run `manual__m07_airflow_authorization` first blocked out-of-scope publication `6d57b50e-6fce-54ff-ab72-2273c63df0ca` with policy authorization failure; Airflow retried the delivery task, then completed after the valid authorized subject configuration was restored; Dataris recognized the existing complete publication and returned `no_change` without another transfer. Its acquisition, integrity, and processing tasks were skipped, demonstrating delivery-only retry. The unauthorized attempt was durably blocked before transfer. The attempt is at-least-once and Dataris records publication attempts; Airflow does not promise exactly once.

Focused integration verification passed 3 PostgreSQL-backed tests; offline focused checks passed 11 tests with 3 deselected. Ruff, formatting, and Pyright passed for changed core modules; DAG lint and formatting pass, the Compose configuration validates, and the running DAG has no import errors. Existing pilot database, storage, assets, and evidence were preserved. The source acquisition branch is configured but was not repeated because the registered asset was available. Logs are ephemeral, the pilot schedule is manual, and broader lifecycle acceptance is not inferred from the configured Bronze quality rule. M07 is complete; M08 remains not started.
## M08 — Agent-Assisted Engineering & CI Integration

| Outcome | Evidence | Status |
| --- | --- | --- |
| Reusable onboarding | Added a registry bundle template and `docs/source-onboarding.md`; onboarding reuses existing source/distribution contracts and validation/plan/apply CLI. | done |
| CI integration | Added Linux GitLab jobs for lock/static/schema/offline, PostgreSQL integration, package runtime, Airflow DAG parsing, and tag FULL verification. Pipeline has not run on a GitLab runner. | done |
| Airflow acquisition evidence | Inspected failures and found pilot mismatch: SCB distribution `f5aa1c45-2374-4bd1-8a03-037517781aa0` returned PC-Axis/octet-stream bytes while Bronze expected CSV `Region`. The failed runs remain recorded. Corrected the pilot storage mount and made the DAG consume upstream asset/evidence IDs. The successful new-source run `manual__m09_nasa_gistemp_zonal_retry` completed all tasks in 23.17 seconds. | done |
| DAG dependency safety | Direct acquisition now returns `dataset_id`, stores content under distribution/asset-specific paths to preserve changed snapshots, and the DAG checks successful returned identifiers rather than `outcome` or stale configured asset references. Dynamic process asset and evidence IDs feed packaging. | done |
| New public source demonstration | NASA GISTEMP v4 zonal annual dataset and its publisher/source/release/distribution/project were registered. Acquisition, full integrity verification, Bronze evidence, packaging, policy-scoped local publication, and publication retrieval completed. See `docs/source-onboarding.md` for authoritative source links and evidence IDs. | done |
| CI validation | Local lock/static/schema/offline, PostgreSQL, package, DAG parsing, rclone, and secret-handling paths reviewed/executed as applicable. GitLab native lint and runner execution are unavailable in the retained environment and remain externally unverified. | done |

The retained pilot's previous successful reuse and delivery-only runs were not repeated. The exact failed SCB mismatch was pilot configuration, not a generic Bronze CSV parsing defect; direct acquisition and Airflow identifier/path mismatches were generic and received focused corrections. NASA's monthly table has an incomplete-year `***` sentinel; Bronze retains the schema/quality limitation and its failed evidence. An initial raw package attempt exposed a generic boundary defect: Frictionless resource validation also enforced inferred source-schema conformance. Packaging now validates the descriptor and BagIt fixity independently, preserving raw source bytes. The official complete-year zonal table remains separately registered. No custom collector or new dependency was introduced. No GitLab runner or native GitLab lint endpoint was available; runner execution is an external limitation, not reported as a pass. M08 acceptance criteria are satisfied; M09 operational assessment has started and remains in progress.

M09 initial pilot evidence is recorded in `docs/source-onboarding.md`: successful run duration, limits, processing evidence, package, full publication readback, manual onboarding steps, and known quality/rights limitations. Recovery was by diagnosing source format/completeness and executing a new correctly scoped run; failed attempts remain preserved. Retry behavior did not solve a deterministic mismatch.

### M09/M10 operational follow-up (2026-12-12)

| Outcome | Evidence | Status |
| --- | --- | --- |
| Raw packaging and schema boundary | Generic packaging fix separates Data Package descriptor validation and BagIt fixity from resource schema conformity. The NASA monthly `GLB.Ts+dSST.csv` raw asset `8aaf5b75-db4c-444b-b25a-f3dd8a0c09c3` (12,890 bytes, SHA-256 `013cf13e48b738c7a15e702c780d85bcc35bb16903e3ad98e88c74850d739b6a`) now packages as `5dbb754e-f331-508d-aa9d-90af42ba68b3`; the package is valid and the payload hash matches. Its incomplete-year sentinels remain processing/quality limitations. Focused regression verifies valid fixity and preserved sentinel bytes while Frictionless resource-schema validation still fails. | done |
| New spreadsheet source | ONS CPIH version 67 registered from official dataset/version and licensing evidence. XLSX acquisition `b0f0b463-f62b-4fa3-a93a-d827aa83091d`, asset `b2f11b78-9d38-403e-a8b0-5a542516cc30` (285,345 bytes), verified; Bronze evidence execution `2bfc8cf4-c665-4060-9696-b80e067b7abe` and evidence asset `b241f71f-b103-4773-9e0c-fc9f5aab137c`; raw package `d68989d2-de9f-5c8e-b0bc-acd252aa439c` validated with matching source/payload SHA-256. XLSX reader is unavailable, so discovery is unsupported and quality is unassessed; no publication was authorized/configured. | done |
| Source diversity | NASA direct CSV, SCB API CSV, FAO ZIP, ONS XLSX runtime, NYC bounded JSON pagination, and deterministic Parquet discovery are demonstrated. Parquet processing as a registered dataset and web-discovered asset handoff remain unverified. | done |
| Repeat execution | `manual__m10_repeat_zonal` succeeded in 27.26 seconds with acquisition reuse of the same NASA zonal asset. New processing evidence changed the package fingerprint, producing immutable publication `c848157e-c5e5-52e1-8489-08aa82a2ea0f`; full readback and completion marker passed. A separate repeat ONS acquisition returned the same hash and asset ID. | done |
| Initial scale measurements | Sub-megabyte retained runs and deterministic 731-byte Parquet discovery are measured; the 1/10/100 MiB scaling curve and reliable process peak/DB maxima were not available. Two-slot/two-workflow Airflow operation and one-slot backpressure were measured. Limits and resource samples are in `docs/source-onboarding.md`; no broad scalability claim is made. | done |
| Concurrency and failure isolation | Temporary NASA and ONS DAG definitions completed concurrently with separate identities; NASA publication readback succeeded while ONS completed processing-only. An invalid ONS package resolution failed before writes while NASA publication completed. With the native pool at one slot, NASA package stayed scheduled during ONS processing and completed after release. The retained workflow/pool were restored to one active run/one slot. | done |

M09 and M10 are complete at the documented pilot boundary. NYC offset pagination is not source-provided incremental acquisition; Parquet discovery is demonstrated, while a registered Parquet Bronze run is not. The sub-megabyte measurements do not establish a 1/10/100 MiB scaling curve or broad catalog capacity. FULL verification completed on this Windows host with official rclone v1.76.1; see M11 closeout evidence below. GitLab runner execution and S3 remain explicitly unverified. At that review, M11 Silver and M12 Gold had not started.

### M11 — Structural Standardization and Semantic Standardization (2026-12-12)

| Outcome | Evidence | Status |
| --- | --- | --- |
| Structural transformation acceptance | Silver converts verified registered CSV assets to immutable Parquet. Retained pilot runs processed NASA GISTEMP zonal annual (146 rows) and the Population by region CSV (290 rows); original hashes remained consistent, leading-zero region codes stayed strings, and all input/output/rejected/duplicate counts were recorded. | done |
| PostgreSQL persistence and recovery | Verifier-owned PostgreSQL 17 run: `python scripts/verify.py integration -- tests/test_silver.py` passed 3 persistence tests. Tests retrieve derived lineage and repeated execution; injected final-publication and asset-persistence failures leave no finalized derived asset/file and preserve the source. | done |
| Semantic transformation subset | Added exact controlled/code-list mappings, canonical concept identifiers, explicit approximate/unmapped/ambiguous handling, configured Unicode normalization, Pint unit conversion, and reuse of structural date/timestamp normalization. Structural and semantic operation fingerprints remain distinct. | done |
| Semantic evidence and pilot | NASA GISTEMP zonal and global temperature anomalies were converted from delta °C to delta °F with exact decimal scale. Global source preamble and `***` null sentinel were handled explicitly. Input/output identities, hashes, fingerprints, rule authority/version/provenance, counts, and processing outcomes are persisted. Global repeat returned the same processing and output identity. See `docs/silver-standardization.md`. | done |
| T07 reference alignment correctness | Fixed duplicate-key overwrite, ambiguous classification, and candidate promotion into canonical identifiers. Exact duplicate rows are one fact; distinct duplicate facts remain ambiguous. Implemented identifier, scoped label, alias, exact/equivalent crosswalk, and composite-key methods with namespace isolation, exact-only enrichment, bounded evidence, and complete aggregate counts. Added verified two-stage Silver lineage and reference dependency fingerprints. | done |
| T07 operational reference pilot | Registered the SCB 2026 municipalities reference (CC0), aligned the retained 290-row Statistics Sweden CSV through a checksum- and fingerprint-verified registered Silver artifact, preserved leading-zero codes, retrieved source/reference/output lineage, repeated with reuse, and changed the configured reference version to verify invalidation. Deterministic ambiguous/conflicting/unmatched cases are registered and retained as fixtures. | done |
| Silver Parquet quality | Added registered Parquet quality assessment with explicit applicability, Arrow schema/type/null/range/uniqueness checks, record reconciliation, bounded evidence, and separate persisted evidence assets. Unsupported, inapplicable, and unknown checks fail closed. | done |
| Operational Silver quality workflow | Airflow DAG `dataris_silver_scb` run `manual__m11_silver_quality_final_pass` succeeded on retained SCB asset `16bf3f8e-2cfe-47a0-af16-ab1ec73c7fc6`. It reused Silver asset `68d0c112-201b-4c4f-8e36-3964257e691f`, execution `d3566d96-2749-42b1-be59-be9c90063622`, and registered transformation evidence `ae1db997-f7f6-42a5-96a9-2c4098f3cc19`. Quality evidence asset `37129176-9bf3-43d6-b204-c5a400e8fa4c` passed five checks: schema (6 fields), required `region_code` (290 rows), string type, nonnegative population (290 rows), and row reconciliation (290 rows); zero violations. Repeat `manual__m11_silver_quality_repeat` returned the same processing execution/output and a new assessment evidence asset. | done |
| Quality failure gate | `manual__m11_silver_quality_final_blocked` persisted an assessment with mandatory `mandatory-absent-field` unknown/not applicable (target absent); Airflow task and DAG failed, and downstream processing completion/publication were blocked. Existing Silver output and source remained intact. | done |
| Silver acceptance and publication | Added append-only PostgreSQL decisions with deterministic fingerprints, mandatory evidence checks, dependency invalidation, CLI evaluation/retrieval, and Airflow gating. Pilot policy `dataris:scb-silver-acceptance-v1` v1 is scoped to project `c38595fa-2101-42b4-a2ca-dbbfed1abc11`. Run `manual__m11_final_acceptance_publish_complete` persisted accepted decision `660cfb6b-a1ea-5bcb-90b6-063c941769a9` for Silver asset `68d0c112-201b-4c4f-8e36-3964257e691f` (SHA-256 `a76bcbff9a3a65ac592c6581550c2f833bb5f624d28200e52064f599001cf7e9`), transformation execution `d3566d96-2749-42b1-be59-be9c90063622`, and quality evidence `c3447755-0658-459c-b233-a3b2b7c0af10`. Package `08e63fd4-cb49-5421-ab6b-c5a36c2ffff2` was published as publication `e1984181-062c-5c64-9b11-4b12ac269956`, attempt `7283d9ca-bd99-48b9-8223-b8f7966a0955`; full SHA-256 readback passed with manifest hash `4093990f0bad461a27a604c766ba226f7f9881286a49b1951d47fa93991c6d3d`. Separate v2 negative policies persisted rejected decision `8d5d0d80-fc68-5b4b-92f0-b4f7f5cf5f8e` and not-assessed decision `640169c7-8886-5857-9731-eeacccfa8414`; both blocked packaging/publication. Direct CLI delivery of the accepted Silver package to the existing Bronze-only destination was blocked and recorded as attempt `148604bf-6132-5d98-a174-8e2d83d658ef`. | done |
| Focused and FULL verification | Python 3.12 locked environment outside the broken `.venv`; imports and focused pytest collection passed. Focused PostgreSQL/migration selection: 12 passed, 28 deselected. FULL: lock, Ruff, formatting, and Pyright passed; offline 245 passed/1 supported Windows symlink skip; PostgreSQL 60 passed/1 supported Windows symlink skip. Combined coverage: 74.0% statements and 64.8% branches. Cached official rclone v1.76.1 Windows binary was used for FULL. | done |

M11 is complete at the retained SCB Silver pilot boundary, including the T07 Reference & Entity Alignment slice. The migration upgraded the existing pilot registry to revision `0010_layer_acceptance` and Alembic reported no schema drift. The Airflow runtime was rebuilt and redeployed without replacing the existing databases or storage; DAG import errors were empty. Historical v1 negative-case decision rows remain append-only records from the initially defective evaluator and were not rewritten; corrected v2 pilot decisions demonstrate `rejected` and `not_assessed`. GitLab runner execution and S3 compatibility remain unverified. Gold Engineering is tracked under M12 below; the retained evidence describes the M11 closeout boundary.

### M12 — Gold Engineering

| Task | Outcome | Status |
| --- | --- | --- |
| T08 | Configuration-driven integration of accepted Silver datasets | done |
| T09 | Integrated Gold quality and versioned acceptance | done |
| T10 | Logical Gold data product registration, packaging, and retrieval | done |

T08 is complete for the constrained DuckDB join/union integration boundary. Explicit casts enforce declared numeric precision and scale, reject overflow and unsafe coercion unless permitted, preserve string identifiers (including leading zeroes), and validate union schemas, aggregation output schemas, key nulls/composites, declared cardinality, row multiplication, matched/unmatched records, and configured record loss. Filtered and rejected rows are reported separately from accidental loss. DuckDB external access is disabled and file access is limited to registered inputs and operation-owned output/temp paths; subprocess environment is allowlisted, timeout terminates workers, and failed execution removes staged output while preserving inputs. Gold requires current accepted Silver decisions whose asset checksum, quality evidence, policy/project scope, and declared dependencies match configuration; outputs remain unaccepted.

The retained NASA global and zonal annual series were compatible for a tagged comparison: both represent annual global temperature anomalies in delta °F against 1951–1980, for every year 1880–2025. The current incomplete 2026 global `J-D` row was explicitly rejected during Silver processing (147 source rows, 146 retained, one rejected). Shared pilot project `7bff65d4-c8b9-4e15-ae5c-d857379c96ff` accepted global Silver asset `e3f0d1ed-878f-4308-9a45-dbf2f70b9dcd` under decision `91c9fed5-c5ad-5d50-bd32-04d0c92ea681` and zonal Silver asset `e6708653-db3f-4e6f-872f-996dc3cf5770` under decision `5b19ec63-2c09-59e8-8fe7-882df5847d62`. The Silver executions were `0e075d28-a2e2-4fc2-92f1-28c679a1611a` and `86cdf186-ffc4-45b7-a61d-d4c4b37f9b29`; their outputs contain 146 rows each and measure 3,734 bytes (SHA-256 `3a83af264224dc03d5c3e34098872314711081b1d2fe1ad5852f3d2e02df6f04`) and 1,546 bytes (SHA-256 `2932aafdcc9b2c9428e4af866f626b8518ff99e9a6e69d78da01ac32b6bc4bea`). Their quality evidence IDs are `741d595b-8331-4fed-9845-e3e9e284ae4c` and `d73f4521-bc27-4f1c-86a6-c0a4f957931e`; all six scoped rules passed for each.

The explicit union produced Gold asset `1f3fe6c3-eaad-4985-894c-cdddc2c7f620` (execution `889032b5-514b-4884-9ed2-dbe92697ce52`), 292 rows, schema `(year int64, source_series string, geographic_grain string, anomaly_f decimal(7,3))`, 1,669 bytes, SHA-256 `c89d876ea95474e22a3ebd03772f4afd40f4993df1ef3610dc3696dc55246a7e`. Both inputs contributed 146 records; all 292 output records matched the configured source/grain/value projection, with no nulls, unmatched records, filtering, or row multiplication. The repeated command reused the same asset and execution. Reaccepting the zonal asset under policy version 2 produced decision `f5164eea-366b-5ec6-b69e-7307763c4ca2`; dependency change invalidated reuse and produced asset `ad72c937-79d8-47df-96e9-8b84ee4684ab`, execution `1f7b7e66-eaed-479f-9766-7b72acd74366`, with the same output checksum and content. Persisted lineage identifies both source asset checksums and acceptance decisions. Retrieved asset and processing records confirm finalized, verified Parquet publication. T09 below records Gold quality and acceptance for the dependency-current output.

T09 assesses the registered Parquet through the shared quality engine and persists portable evidence bound to the Gold asset checksum, execution, integration configuration hash, and accepted input dependencies. The NASA quality policy evaluated 11 declared checks: output schema and precision, required source-series identity, composite uniqueness, annual range and year-pair coverage, per-series contribution, record reconciliation, global scope, paired-series delta, unit/baseline consistency, and current input references. All 11 passed over 292 rows with zero violations; evaluation coverage had no unknown, unsupported, or inapplicable checks. The current Gold asset is `ad72c937-79d8-47df-96e9-8b84ee4684ab` (execution `1f7b7e66-eaed-479f-9766-7b72acd74366`, 1,669 bytes, SHA-256 `c89d876ea95474e22a3ebd03772f4afd40f4993df1ef3610dc3696dc55246a7e`). Quality evidence `34d9d877-1c25-4dd8-b0a9-7a2aab28c9da` (SHA-256 `085e1e5c2c1b70fc77f5cb4e639dc53ea4c10c93f3888f77e961d0d339755fac`) and Gold acceptance decision `2857e0c2-717f-5c5f-aab0-0f14b74c14fb` are persisted under policy `urn:dataris:m12:nasa-global-series-comparison-acceptance` v1. Acceptance records the effective integration configuration SHA-256 `c1eacbcd3452de294499a428b03d6c8df79aef8d298e268aa90e968f8e540997`, quality evidence, and both upstream acceptance fingerprints.

T10 registered logical product `a28ff8bc-9d2d-48a1-9c07-9a85c819dd99`, version `sha256:2a8d9b19928b0e991cb328c6ea4b22f7dbe0b63a420aa1cb17e49c3f61c6b878`, associated with the accepted Gold asset and its checksum. The product description preserves both source-series labels, shared baseline, annual grain, provenance, intended comparison use, and access limitations; it explicitly disclaims independent geographic observations or additional independent measurements. Product registration and retrieval are append-only and repeatable; equivalent accepted reruns resolve to the same logical version, while a changed descriptor for the same asset is rejected. Airflow run `manual__m12_nasa_gold_packaged_valid` completed integration, quality, acceptance, product registration, package build/validation, delivery decision, and record retrieval. Package `7c773f3a-7af5-5c69-a961-17e1617ab8ec` (fingerprint `d32866233b4dc5f2597509eb2dcf41dbf4a568c8fa39789a48ea4899c08991ff`) validated with one resource. Repeat run `manual__m12_nasa_gold_repeat` reused the Gold execution, product version, and package. Publication status is explicitly `restricted` (`rights check pending`); no destination or publication was configured because NASA redistribution rights and scoped project authorization were not established.

Negative cases cover failed mandatory quality (persisted as `fail`, leading to a rejected Gold decision), missing quality evidence (`not_assessed`), dependency change invalidating integration reuse, descriptor mismatch preventing product-version reuse, and Gold delivery authorization denial for unknown redistribution policy or rejected acceptance. The Gold path uses the existing quality, acceptance, registry, package, delivery authorization, and Airflow capabilities; it adds no processing engine or publication bypass. Unmatched, rejected, filtered, and row-multiplication thresholds can be assessed from registered integration metrics when explicitly configured; the NASA tagged union has no join-rejection stage and therefore uses its observed contribution, reconciliation, and zero-loss evidence instead.

Focused Gold verification passed: 18 offline tests and 5 PostgreSQL tests, with no skips. PostgreSQL coverage includes registered multi-input lineage, product creation and repeat reuse, changed acceptance policy, changed dependency, failed quality, insufficient evidence, descriptor mismatch, and preservation of source assets under database/publication/worker failures. FULL verification passed after adding forward migration `0012_product_version_index`; the already-applied revision `0011_gold_products` remains unchanged. The full run passed `uv lock --check`, Ruff, formatting, Pyright, 263 offline tests, and 65 PostgreSQL tests. It reported only the two named Windows symlink-capability skips (`test_local_storage.py` and `test_registry.py`); third-party deprecation warnings were non-failing. Combined coverage was 75.7% statements and 63.2% branches. The full operational delivery regression used rclone v1.76.1; its archive SHA-256 matched the included checksum manifest. The earlier T08 worker measurements remain recorded above; no additional benchmark campaign was run.

M12 is complete at the accepted, versioned NASA Gold product pilot boundary. The retained product is package-validated and retrievable; publication remains restricted pending source-rights evidence and scoped project authorization. M13-A and M13-B were not yet started at the time of this M12 closeout.

## M13 — Production Hardening

| Task | Outcome | Status |
| --- | --- | --- |
| M13-A | Runtime safety, authorization boundaries, and single-host reliability | done |
| M13-B | Operational hardening and release readiness | done |
| M13-C | Final engineering-engine acceptance and release readiness | done |

M13-A closed direct HTTP redirect and byte-limit gaps, Silver delivery version/scope checks, Gold product-version checks, and Airflow task errors that exposed captured stderr. Distribution and API acquisition now default to a 100 MB total byte cap; API responses stream under the cap, redirects and pagination links stay on the configured origin, and actual requests have explicit bounds. Selected-response staging enforces its byte cap while copying. Delivery rechecks the accepted asset's finalized state and checksum, the Silver dataset/version or registered Gold product version, project, and acceptance identity before applying redistribution policy. CLI, verifier, and migrations require Python 3.12; CI pins uv 0.11.28 and selects Python 3.12. Scrapy was corrected from 2.14.1 to 2.14.2 for the applicable high-severity remote `Referrer-Policy` import defect.

Focused verification passed: 21 offline tests (including native rclone 1.76.1), three PostgreSQL integration tests covering bounded API acquisition, interrupted/cross-origin direct acquisition, and direct CLI denial/authorized delivery, plus Ruff, formatting, Pyright, and `uv lock --check`. The verifier-owned PostgreSQL workflow was used. No FULL run was performed. The Windows rclone 1.76.1 archive matched the official SHA-256 manifest (`dd427474e0cdb8bf1461c742340c893f153ec7bede92e5c1c80659248ec1dfa8`); the existing CI Linux amd64 hash also matched that manifest.

Supply-chain review on 2026-12-13: locked runtime audit reports 15 advisory records across Scrapy 2.14.2 and Twisted 25.5.0, including aliases. The remaining Scrapy high findings concern the unused S3FilesStore large-file path (CVE-2017-14158; no fix listed) and S3DownloadHandler signed HTTP (fixed in 2.17, but Dataris configures neither Scrapy S3 handler nor S3 publication). Twisted findings concern `twisted.names`, Conch, IMAP, IRC, `twisted.words`, and the Twisted HTTP server; Dataris configures Scrapy's threaded system resolver and does not expose those server/protocol handlers. The test-only dependency group audit reported no known vulnerabilities in 119 packages. There is no dedicated secret scanner installed; tracked-file checks found no private-key, common token, credentialed PostgreSQL URL, or secret-bearing file matches. Runtime images use versioned tags, but Apache Airflow, rclone, PostgreSQL, GitLab's Python image, and the rclone executable are not all digest-pinned or verified by Dataris at runtime.

Remaining risks: no OS-level memory/CPU isolation is claimed; DuckDB's memory and temp settings are engine limits. Same-host acquisition checks do not pin DNS answers or block private addresses, so configured hosts still rely on trusted operator scope and host egress controls. The low-level Python publication function accepts a caller-supplied authorization record; it validates its shape and scope but cannot establish who supplied it. Keep direct Python callers trusted. These remain explicit deployment limits.

### M13-B — Operational Reliability, Deployment and Recovery

| Outcome | Evidence | Status |
| --- | --- | --- |
| Canonical modular Compose deployment | `deploy/compose.ps1` coordinates the retained `dataris-public-pilot` and `airflow` projects, their existing named volumes, shared pilot network, separate PostgreSQL services, explicit migration actions, health checks, and graceful stop order. Compose configuration validated and both databases plus API, scheduler, and DAG processor were healthy after restart. No startup migration is run. | done |
| Runtime and native transfer provenance | Python 3.12.13, Airflow 3.4.0, PostgreSQL 17.12, and rclone 1.76.1 image references are digest-pinned. The rclone build checks its version, Linux amd64 target and binary checksum. Windows amd64 rclone 1.76.1 archive matched the official manifest: SHA-256 `dd427474e0cdb8bf1461c742340c893f153ec7bede92e5c1c80659248ec1dfa8`. | done |
| Persistent operational logs | Airflow task logs bind to the retained managed `airflow-logs` directory and survived application container recreation; API retrieval and filesystem readback succeeded. Docker `local` logs use five 10 MB rotated files. Run and task history remains in the separate Airflow metadata PostgreSQL volume. | done |
| Coordinated isolated backup and restore drill | With workflow/API writers quiesced, custom-format dumps and managed storage/log copies were captured as one labeled recovery set. Isolated restore counts matched source: registry assets/acquisitions/processing/acceptance/products/packages/publications/attempts `110/33/48/18/1/11/9/23`; Airflow dag runs/task instances/logs/jobs `51/462/1374/73`. All 110 restored locations matched registered byte sizes and SHA-256 values (0 mismatches, 3,921,859 bytes). Representative Bronze, Silver and Gold assets and processing/product/package/publication records were retrieved. A missing preserved path with checksum-identical bytes already present was safely repaired by a no-overwrite copy before recapturing the set; details and dump hashes are retained in the external drill recovery notes. The isolated drill did not restore over pilot volumes. | done |
| Restart and retry recovery | Explicit Alembic upgrade and Airflow metadata initialization completed; neither ran as a side effect of startup. The canonical startup reused original populated volumes. All 110 asset checks and prior publication retrieval succeeded following restart. Existing Airflow run history and failed/blocked publication attempts remain available. | done |
| Deployment security controls | Compose PostgreSQL, Airflow, Python and rclone images are pinned by digest. SimpleAuthManager password is persisted outside containers with host ACLs; API binds to loopback. Dataris/Airflow low-level publication is documented as a trusted-caller boundary. Redirects are same-origin bounded, but DNS rebinding/private-address access is not enforced; Windows Docker Desktop egress restrictions are unverified, so source hosts/configuration remain trusted operator inputs. No complete SSRF boundary is claimed. | done |
| Gold delivery evidence at M13-B closeout | NASA redistribution remains unauthorized and was not published. Focused isolated PostgreSQL tests passed accepted Gold assessment/product registration and native-rclone local publication, policy denial, full SHA-256 readback and retry/retrieval behavior using synthetic permissioned demonstration inputs. A single integrated persisted Gold-to-rclone demonstration was not part of M13-B closeout; it was completed and recorded under M13-C below. S3 remains unavailable. | done |
| Focused verification | `uv run --locked --group test python scripts/verify.py integration -- tests/test_gold.py::test_gold_quality_acceptance_and_product_version_registration tests/test_packaging.py::test_operational_cli_delivery_pilot_with_native_rclone`: 2 passed, 0 skipped on the verifier-owned PostgreSQL 17 service with approved native rclone v1.76.1. Core/Airflow Compose config, image builds, health, explicit DB operations, API task-log retrieval, registry connectivity, and restored bytes/records were also checked. FULL verification was not run. | done |

Operator procedures are in `airflow/README.md`. The Windows-host recovery set is retained outside the repository under `Dataris-M13B-Recovery-Drill-20261213`; it excludes secrets and private keys, which must be recovered from the approved secret store. M13-B is complete at the bounded single-host operational scope.

### M13-C — Final Engineering Engine Acceptance and Release Readiness

| Outcome | Evidence | Status |
| --- | --- | --- |
| Persisted synthetic Gold-to-publication workflow | Retained Airflow run `m13c-synthetic-gold-publication-20261213-rerun1` succeeded through registered acquisition of two owner-created CC0 demonstration datasets, verified integrity, Bronze, Silver and Gold processing, Silver/Gold policy acceptance, product-version registration, package construction/validation, scoped delivery authorization, native rclone local publication, full SHA-256 readback, and persisted product/package/publication/lineage retrieval. One initial Airflow attempt is preserved as failed evidence; its quality-schema mismatch was corrected and the focused assessment passed before the successful rerun. No NASA product was modified or published. Detailed owned inputs/configurations are in `config/demonstrations/m13c/`. | done |
| Product, package, publication, and lineage | Gold asset `3b8846e3-457e-4c60-8f00-8afcb8ab2452`, integration execution `3181e66e-c29b-430e-ad9e-3070a86b4e40`, SHA-256 `3efeb016fb749ce06b7f42434ac6d64ca6e33ca9a5c64bf5ee15b1c6c9103b95`; accepted Gold decision `11bf6517-7c67-526b-a5c3-5da95a7c7ab1`; product version `sha256:c62f6e61a1dc3c76324c753fd2bd084efbd3e26a57e63f1c55335195ddeed249`; valid package `bf4167b9-d7ca-564e-b171-fba45693c89b`, fingerprint `0bda5168ee4cf44237601f45eb6a42e813eb8f9f1bc32bc1afb9d4d5657dcad6`; successful publication `18856fa0-bd2b-5fd3-add9-58a829b7ecd8`, attempt `d7948e98-5782-4bc1-beb7-d7541aa1a871`. Persisted lineage names both accepted Silver input assets/decisions. Independent native `rclone check --download --one-way` reported zero differences and six matching files. Consumer acknowledgement was not requested. | done |
| Clean install and first use | Clean external CPython 3.12.13 environment synchronized from `uv.lock`; sdist/wheel built and wheel installed from the artifact. Installed CLI version/help, packaged Gold schema and migration, psycopg, DuckDB, PyArrow, and openpyxl were available. A separately owned disposable PostgreSQL 17 service passed CLI connectivity check and explicit installed-package Alembic migration; current revision was `0012_product_version_index (head)`. Documented Quick Start commands/profile wiring and both native Compose configurations were checked. No repository-root environment was created. | done |
| Retained deployment acceptance | Existing M13-B Compose projects and populated volumes were reused. Registry migration and Airflow metadata initialization completed explicitly; all five database/API/scheduler/DAG-processor health checks were healthy, DAG import errors were empty, and status/log interfaces worked. Both native Compose configurations validated. The documented stop/start recovery cycle completed cleanly; all five services returned healthy and Airflow retained the failed and successful M13-C run history. No volume was replaced. | done |
| Documentation and repository consistency | README and architecture state the trusted single-host CLI/Python/Airflow release boundary and distinguish examples from guarantees; restrictions remain source-specific. M13-C fixture documentation records the limited synthetic-data permission. No software license was selected or legal open-source claim made. Generated environments/caches/secrets are not tracked; `airflow/config/database.yml` is a tracked example configuration. `git diff --check` passed. | done |
| Final FULL verification | On locked CPython 3.12.13 with native Windows amd64 rclone 1.76.1 and the verifier-owned disposable PostgreSQL 17 service: `uv lock --check`, Ruff, formatting, Pyright, offline suite, PostgreSQL integration, migration consistency/drift checks, runtime package verification, and git diff checks passed. Offline: 266 passed, one supported symlink-capability skip, 66 deselected. PostgreSQL: 65 passed, one same supported skip, 267 deselected. No failures or unexpected skips. Combined first-party executable-code coverage: 76.1% statements and 63.7% branches (5,383/7,071 statements; 1,743/2,738 branches). | done |

The supported initial pre-1.0 boundary remains a single-host, trusted-operator engineering engine: CLI/Python runtime, Airflow orchestration, registered acquisition and preservation, Bronze/Silver/Gold processing, policy-based acceptance, versioned products, authorized local publication, and backup/recovery. Multi-user application authentication/RBAC, public application API, dedicated engineering frontend, comprehensive SSRF/network-egress enforcement, S3 acceptance, broad distributed scalability, GitLab runner execution where unavailable, and formal security/compliance certification remain unverified or deferred. Operational prerequisites include CPython 3.12, locked dependencies, PostgreSQL 17, Docker Compose for the supported deployment, protected host configuration/secrets, trusted source/configuration scope, native rclone 1.76.1 for local publication, explicit migrations, and authorized destinations. Public release still requires the owner's software-license, publication, and release-artifact/version decisions; source-specific rights must be established for any restricted input. The current project version is `0.1.0`, suitable as an initial controlled pre-1.0 release recommendation. No tag, package publication, license, or remote push is authorized by this closeout. M13 is complete at this documented bounded engineering-engine acceptance; no M14 work is included.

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

## Phase II — Self-hosted application platform

Phase II follows the published v0.1.0 M00–M13 baseline. Existing history above and below is retained as release evidence; these proposed milestones do not reopen completed work. Milestones are ordered by dependency and may overlap only after API, persistence, and security ownership boundaries are agreed. Each milestone is a demonstrable vertical slice, uses real registry/runtime records, and selects focused verification during development; PostgreSQL integration is mandatory whenever its persistence behavior changes. Comprehensive verification belongs at M14 foundation acceptance and M24 closeout, not every small change. Publish smaller compatible releases after usable slices; do not wait for governance or AI.

### M14 — Platform Foundation

#### M14-A — Application foundation and first status interface (done)

Implemented as a separate `apps/api` FastAPI application and `apps/web` React/TypeScript/Vite client. The API exposes only `GET /api/v1/health`, `/api/v1/ready`, and `/api/v1/status`, with typed OpenAPI responses; no project, catalog, asset, or engine-operation endpoints exist. It reuses the engine's PostgreSQL settings, lazy connection pool, and connection health check, disposes the pool on shutdown, and never migrates. The API uses a separate locked dependency group; the published engine package metadata still contains no FastAPI or Uvicorn dependency.

The browser displays live application/engine versions, the supported CPython runtime, database readiness, and safe capability flags. The application remains loopback-bound and does not implement placeholder authentication or authorization. A locked npm configuration, Tailwind tokens and shadcn-style primitives, React Router, TanStack Query, responsive workbench shell, loading/error/recovery states, and focused browser journey are in place. The browser journey passed against the real Compose API and existing PostgreSQL service: database ready, `/overview` refresh, disabled future navigation, 390px layout/menu, API container outage, and recovery. Screenshots: [desktop status](apps/web/artifacts/status-overview-desktop.png) and [recovered status](apps/web/artifacts/status-overview-recovered.png).

**Verification:** 11 focused API tests passed; repository Ruff and Pyright checks passed; frontend `npm ci`, typecheck, lint, 2 component tests, production build, and production dependency audit passed; Playwright browser journey passed. `uv lock --check` and engine CLI help passed. A CPython 3.12 wheel build confirmed that FastAPI/Uvicorn remain outside the engine's core `Requires-Dist` metadata. No engine source, migration, Airflow, registry, or acceptance behavior changed. One upstream Starlette deprecation warning remains when its test client selects the existing `httpx` package.

| Task | Outcome | Status |
| --- | --- | --- |
| M14-A | Application foundation and first status interface | done |
| M14-B | Identity, authentication and authorization foundation | done |
| M14-C | Workspaces and project management | done |

#### M14-B — Identity, authentication and authorization foundation (done)

The API uses Authlib 1.9.11 for provider-neutral OIDC Authorization Code flow with S256 PKCE and a backend-managed opaque application session. Verified `(issuer, subject)` pairs resolve to persisted local identities. PostgreSQL revision `0013_application_identity` adds users, hashed sessions, security audit events, role/permission definitions, scoped assignments, foreign keys, uniqueness, checks and indexes. Platform grants are deny-by-default; the explicit `dataris-admin --issuer … --subject …` bootstrap grants the platform administrator role without a default account or first-user privilege. The current protected probe and UI demonstrate permission denial and authorization; no workspace/project data API or duplicate project identity was added.

The loopback Keycloak development profile and generic issuer/client/callback/web-origin settings are documented in [identity and access](docs/identity-and-access.md). Deployed callbacks require HTTPS and secure cookies. Provider tokens are not persisted; local session cookies are HttpOnly, SameSite=Lax and Secure in deployment, CSRF-protected mutations validate the cookie/header against the stored digest, and logout revokes the local session. Provider SSO logout is not performed.

Real Chrome acceptance used Keycloak, the Dataris API, and a separate PostgreSQL 17 instance. It passed unauthenticated 401, actual provider redirect and S256/state/nonce, identity persistence/profile, authenticated permission denial, explicit administrator grant, authorized protected access, refresh, logout, and terminated-session replay rejection. Screenshots are retained outside Git under `.cache/m14/`. PostgreSQL verification passed four identity/session/authorization regressions and five migration upgrade/repeat/drift/rollback tests. Focused API tests passed (14); backend Ruff and Pyright passed; frontend typecheck, lint, tests, and production build passed. No existing database volume, Airflow service, migration, engine interface, registry semantics, or stored operational record was changed.

**Remaining boundary:** Assignments support scope labels for later use, while this slice evaluates platform grants only. Workspace/project memberships, project authorization and project/catalog views remain M14-C. Bootstrap is an explicit trusted-operator command; role revocation and broader administration UX remain future work. OIDC provider certification and provider-wide logout are not claimed.

#### M14-C — Workspaces and project management (done)

**Objective:** Add the minimum workspace and project membership context needed to authorize real project-scoped application views over existing Dataris project identities.

**Scope:** Add persisted workspace identity, description, status, timestamps, memberships through scoped role assignments, and application associations over existing registry project UUIDs. Implement authorized workspace/project create, list, retrieve, descriptive update, archive, member management, and explicit platform-authorized association of retained registry projects. Keep registry projects canonical and audit changes without copying operational records.

**Exclusions:** Catalog duplication, billing/invitations/enterprise organization management, destructive project deletion, source acquisition, arbitrary engine operations, and future M15 catalog workflows.

**Dependencies:** Completed M14-B identity/session and persisted permission foundation; review existing project ownership/configuration semantics before adding associations.

**Deliverable and journey:** Authenticated users select bookmarkable workspace/project routes, manage projects and scoped members, and only see resources allowed by persisted membership; removal or archival immediately conceals resources.

**Verification:** Revision `0014_workspaces_projects` passed empty-to-head and `0013`-to-head upgrades, repeated upgrade, schema drift, and preserved registry project checks. The representative registry integration passed independently; all 32 registry tests passed as a group except the named Windows symlink capability skip. The affected API identity/workspace set passed 9 tests. Real Chrome acceptance passed against the persistent Keycloak realm, API and PostgreSQL: both users authenticated, explicit administration was audited, workspace and project membership were scoped, an existing registry project was associated, cross-scope and direct API denials held, metadata update and archive history were verified, refresh restored the session, and logout revoked sessions. The stop/start persistence check confirmed that Keycloak identity and workspace data remained available. Frontend typecheck, lint, 2 component tests, and production build pass; backend Ruff, format, Pyright and lock checks pass. Final FULL verification passed its offline and PostgreSQL integration suites, coverage reporting and cleanup; the only skips were the explicitly reported Windows symlink capability cases. Combined measured coverage was 74.9% of statements and 63.1% of branches.

M14 is complete at the stated local authenticated application boundary. Broader provider logout, role revocation, enterprise organization management and catalog workflows remain outside this milestone.

### M15 — Data Catalog

**Objective:** Make existing canonical registry records discoverable and safely explorable within authorized workspace/project contexts.

**Delivered API:** `GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/{kind}` and `GET .../catalog/{kind}/{entity_id}` cover datasets, sources, publishers, collectors, assets, releases, snapshots, and distributions. The dataset evidence route returns persisted schema, profile, quality, processing, and acceptance evidence. The asset preview route accepts only a registered location ID. Additional routes provide role-derived catalog capabilities, descriptive registration/updates, explicit identity lookup/candidate resolution, shared-record discovery, association/deactivation, and unverified external-identity linking.

**Delivered frontend:** Project-context routes provide table-oriented list/search/sort/pagination pages and record detail pages, relationship/version navigation, registry forms, metadata editing, explicit identity resolution, persisted evidence summaries, and registered-asset preview. The URL retains workspace, project, view, search, sort, and offset state. Permission-derived capability responses hide controls the current identity cannot use.

**Security boundary:** Registry queries scope records before search, count, sort, pagination, relationship expansion, and serialization. Shared candidates require existing project/workspace read access and association permission; a known UUID cannot attach a canonical dataset/source through registration. Descriptive candidates never merge records. Source configuration is omitted. Asset content permission is evaluated separately from metadata visibility. Preview requires a registered available/verified local location, checks path containment and SHA-256, reads only bounded CSV/Parquet content, and limits files to 5 MiB, 100 rows, 50 columns, 4,096 cells, 4 KiB per cell, 512 KiB response, and a processing deadline. Unsupported or unauthorized previews return an unavailable state. No processing or network acquisition is triggered.

**Retained-data and browser evidence (2026-12-13):** The canonical application, Keycloak, and PostgreSQL remained on the existing `dataris-public-pilot` deployment and volumes. A real administrator inspected dataset `dc8dc5ca-70ba-47e0-97fb-d22ae45da9e4` (“M13-C synthetic annual global series”), its retained source/publisher, release, distribution, registered assets, schema/profile results, and accepted quality decision. The registered synthetic `global-series.csv` asset was previewed from its verified location. The browser journey updated a permitted descriptive dataset record, associated the same canonical dataset UUID with the existing second project, refreshed/restored the detail route, and verified the restricted second identity could not search, retrieve, mutate, or cross-workspace access the record. Unauthenticated access returned 401. No duplicate catalog database or canonical dataset was created.

**Verification:** Canonical setup/start/readiness passed with locked `.venv-app` and existing identities. Focused verifier-owned PostgreSQL integration passed for catalog scoping, missing-evidence states, source configuration redaction, verified-location preview, size/cell limits, identity linking/resolution, UUID registration bypass denial, explicit canonical association, content-vs-metadata permissions, and viewer capability flags. Ruff and Pyright passed for affected backend modules. Frontend typecheck, lint, 4 component tests, and production build passed. The real Keycloak browser journey passed and saved current screenshots under ignored `apps/web/artifacts/m15/`.

**Limitations:** The selected retained dataset has no snapshot record to inspect. The real preview journey demonstrated CSV; the Parquet reader path is implemented but was not demonstrated against a retained Parquet asset. No new migrations, dependencies, acquisition, processing, automatic identity merge, or licensing/quality claims were introduced.

**Status:** M15 is done at this tested retained-record boundary. M16 remains planned and was not started.

### R03 — Project storage integration (complete 2026-12-16)

The interrupted R03 working tree was recovered without discarding R02 or partial M16 changes. It contained a forward migration, project storage policy and allowlist persistence, capability reporting, S3-compatible adapter code, API routes, and a project storage page. The exact previously reported migration assertion output was not retained. The migration-focused PostgreSQL test passed on rerun: revision `0015_project_storage_policies` upgraded empty and prior-head schemas, repeated safely, preserved seeded records, produced one head, and passed `alembic check`. The first attempted verifier run had failed before pytest because uv selected the locked default `.venv`; using the required `.venv-app` resolved that environment issue.

The PostgreSQL API journey then exposed a distinct confirmed defect: application uploads sent a `metadata` property rejected by `asset.schema.json` (`unevaluatedProperties`). The asset contract now admits structured metadata, and the real upload route regression passes through SHA-256 verification and finalization. An additional preview type boundary fix passes Pyright. Retained work also includes multi-location project allowlists, purpose destination policies, authorization/audit checks, safe configuration redaction, local capacity visibility, verified local and S3 preview code, S3 ranged reads, staged non-overwriting writes, endpoint-tested conditional creation, and cleanup attempts. A real Keycloak browser journey passed using a synthetic workspace/project to save and read a local preserved-data policy. The existing authenticated browser persistence workflow passed after the canonical API/frontend rebuild.

Isolated PostgreSQL migration acceptance passed. Final FULL verification on Windows CPython 3.12.13 passed lock, Ruff, formatting, Pyright, 298 offline cases (one allowed Windows symlink skip), and 74 PostgreSQL cases (one allowed Windows symlink skip); combined coverage was 73.3% statements and 61.9% branches. The operational registry advanced from `0014_workspaces_projects` to `0015_project_storage_policies`; the 128 registered assets and 17 existing projects remained, plus one synthetic workspace/project created by the browser storage acceptance. Existing asset records and locations were not rewritten. All eight canonical services remained healthy at `http://127.0.0.1:8088/`.

Those statements described the tree before R03-B and R03-C. See the later closeout entries for current capability and acceptance evidence. No new dependency was introduced; boto3 was already declared and locked.

### R03-B — Storage management and project quota enforcement (intermediate)

Added revision `0017_storage_quotas`: storage roots gain an enabled flag, and project quotas plus operation reservations persist per project. Existing projects are seeded with compatibility limits so their current application upload behavior remains available after migration. Reservation changes lock the project quota row; retries reuse the unique project/operation identity, finalization associates the committed reservation with the canonical asset, and committed logical usage counts distinct byte sizes so duplicate asset references do not add another charge. Failed uploads release their reservation; abandoned active reservations remain visible and consume capacity until explicit reconciliation (global recovery is R04). Physical backend usage/replication is not inferred from logical project usage.

The API now supports workspace-authorized storage registration/list/update, configuration immutability after project assignment, enable/deactivate checks against selected policies, capability and connectivity reporting, project allowlists, eight project storage purposes, and quota reads/updates. Storage configuration responses omit paths, endpoints, and credential references. Local/mounted capacity is reported from the filesystem; S3/rclone capacity is unknown. Upload uses bounded incremental reservations and still rejects above the fixed application ceiling. Trusted CLI processing remains compatible and remains outside application quota enforcement; this boundary is explicit. S3 publication and arbitrary URL acquisition remain unavailable.

Project storage UI exposes registered roots, root capabilities and active state, compatible project destinations, and committed/reserved/available quota values and limits. It uses the existing bookmarkable project storage route. Registration accepts the existing storage schema; operator-supplied environment variable names are references only.

Operational acceptance (2026-12-16): recovered and reused the retained `airflow/.env`, `airflow/.identity` credentials/realm, and `C:/Users/Win 10/Dataris-pilot` configuration/storage mounts. Explicitly applied migration `0017_storage_quotas`; canonical Alembic head is `0017_storage_quotas`. Rebuilt/restarted only API and frontend, preserving the existing eight-service deployment and public address. All eight canonical containers report healthy and `/api/v1/ready` returns 200. Database evidence before synthetic acceptance contained 128 assets, 2 registered roots, and 1 project policy; the prior assets and policy were left intact. Synthetic acceptance records are retained for review.

Real authenticated browser/API acceptance used the persistent Keycloak administrator and member. The administrator registered two local roots, updated configuration, validated backend capabilities/connectivity in the API and UI, selected separate compatible preserved-data destinations for two projects, and received 409 when trying to deactivate a policy-selected root or remove its permitted assignment. The member received 404 for storage registration, destination selection, quota changes, and connectivity operations. Current screenshots are retained under ignored `apps/web/artifacts/r03b/` (`storage-admin.png`, `storage-member.png`, `quota-accounting.png`).

Upload acceptance on a synthetic project configured to a 32-byte quota recorded: before, committed 0/reserved 0/available 32; after a 4-byte upload, committed 4/reserved 0/available 28; after a rejected 33-byte upload, committed 4/reserved 0/available 28; after concurrent 16-byte uploads, one request returned 200 and one 413, with committed 20/reserved 0/available 12. PostgreSQL held one 4-byte and one 16-byte committed reservation plus two released zero-byte reservations; exactly two assets were accepted. SHA-256 from the stored bytes matched each API result. Cross-project use of the other project's dataset returned 404 and did not add usage. PostgreSQL tests verified concurrent reservation serialization, idempotent retry/finalization settlement, release behavior, and rejection above the temporary limit. The complete authenticated PostgreSQL workspace test also passed against an execution-owned SeaweedFS S3-compatible endpoint with synthetic credential references, including connectivity and staged object readback. The endpoint and verifier-owned PostgreSQL container were removed after the run.

The focused migration/quota PostgreSQL run passed 7 selected tests; the workspace storage/API/PostgreSQL run passed 1 selected test; the broader affected run passed 6 selected tests. Ruff check passes for affected backend files. Frontend typecheck, lint, and production build pass; ESLint now ignores generated `.cache`, build, coverage, dependency, and Python environment directories without deleting retained evidence. Pyright reports one unrelated existing `src/dataris/silver.py:1041` optional member issue. Ruff format over the full API tree also reports an unrelated existing formatting difference in `catalog.py`; changed files pass format checks.

Trusted standalone CLI acquisition/processing remains an operator-managed boundary without application project identity and is documented separately from future engineering execution integration. No M17 workflow was built. Reservations cover authenticated uploads and abandoned reservation reconciliation is exposed through the existing storage recovery controls. Operation-owned materialization recovery remains separate from application-wide execution recovery. R03-B operational acceptance is recorded; see R03-C below for lifecycle closeout and remaining backend boundaries.


R03-A2 connects standalone discovery/profiling and quality assessment to the shared registered-asset resolver with bounded integrity-verified local materialization. Catalog preview supports registered S3 Parquet and CSV: the actual authenticated API test verified expected Parquet columns/rows, the 5 MiB/row/cell bounds, full SHA-256 and size, project storage assignment, viewer content denial, and temporary cleanup. Project authorization is enforced at preview and registered resolution; Silver quality accepts an explicit storage allowlist and rejects unassigned roots. Remote acquisition upload was finalized by the authenticated API path using an explicitly selected project destination; SHA-256, byte size, finalized registry state, and empty S3 staging prefix were checked. The shared staged finalizer also passed a direct registered remote output/readback operation with checksum and size.

Registered remote Parquet packaging produced a valid one-resource Data Package and BagIt package, with manifest fixity and unchanged source checksum. The existing authorized publication workflow completed to a disposable local destination through the transfer boundary and verified full readback integrity. S3 storage finalization (conditional immutable object creation plus registered checksum/readback) is supported for selected producers; this is distinct from formal S3 publication. S3 publication remains unavailable because an exclusive single-writer guarantee is not established. Silver remote quality produced persisted assessment evidence and cleaned its materialization; the persisted policy result was `fail` because the synthetic output schema comparison rule was violated.

### R03-A final integration closeout (2026-12-16)

**A1/A2 evidence reconciliation:** A1's retained RustFS evidence records a real hybrid pipeline: S3 source and intermediate Silver inputs, local Bronze/Silver/evidence processing, local DuckDB workspace, and S3 Gold output, with Gold quality/acceptance and lineage. This valid evidence is preserved at `docs/evidence/r03-a1-acceptance.json`. A2's phrase “complete remote Bronze-to-Silver-to-Gold journey outstanding” was an evidence classification issue: it described a fully remote intermediate-output journey A2 had not run, not an A1 regression. No A1 stage was repeated.

**Remote Bronze evidence:** The producer now sends object-storage supporting evidence through operation-owned staging and `finalize_staged_asset`; local evidence keeps its established atomic local path. A live disposable RustFS run registered the remote evidence, read the object back, and matched the SHA-256 with the execution provenance. Bronze reusable-evidence validation now uses the registered backend resolver, so remote evidence can be integrity checked. Identities, provenance refs, checksum verification, and non-overwriting finalization are retained.

**Gold consumer boundaries:** Remote accepted Silver dependencies now resolve through the shared registered-asset resolver and remain in bounded materialization for the worker lifetime; remote Gold output reuse checks its registered object directly. Accepted Silver quality-evidence verification uses the same resolver. The acceptance decision loader now reads registered local or remote quality evidence through that resolver with a 5 MB bound. Local path behavior remains compatible. Local PostgreSQL tests pass for Gold integration, reuse, quality, accepted evidence, and failure cleanup. Live RustFS acceptance exercised Bronze evidence and Silver remote processing/quality; the complete remote Gold integration/output-reuse journey was not rerun in this closeout.

**Silver quality semantics:** The retained A2 synthetic failure is expected: assessment execution and evidence persistence succeeded, while a schema comparison rule failed and the policy result was `fail`. Successful execution, rule outcomes, and acceptance decisions remain separate. Quality rules were not weakened. Local integration tests pass for persisted quality and acceptance decisions.

**Storage capability matrix:**

| Backend | Direct local access | Direct remote access | Bounded materialization | Supported local output | Supported remote output | Transfer-only behavior | Explicitly unsupported |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Local filesystem | Yes | N/A | Not needed | Yes, atomic local finalization | No | No | Operations are limited to contained registered paths |
| Network filesystem | Yes, mounted path semantics | N/A | Not needed | Available through mounted filesystem operations | No | No | Strong consistency and atomic rename are not guaranteed by the capability contract |
| S3-compatible object storage | No | Yes: object streams, metadata, listing, and byte ranges | Yes, bounded by configured byte/disk limits and full integrity verification | Yes | Selected outputs via conditional staged finalization and checksum/readback | No | Formal S3 publication, unrestricted path consumers, objects over the staged-copy limit, and universal remote processing |
| `rclone_remote` | No | No application-level direct reads/writes | No | No | No | Yes | Direct processing and publication |

Direct S3 availability does not imply that every path-oriented engine can consume objects directly. Packaging and preview use registered remote inputs; processing engines that require paths materialize bounded verified copies. Formal S3 publication remains disabled until the exclusive-writer requirement is safely established. Arbitrary M16 URL acquisition remains disabled.

**Focused verification:** Changed backend modules pass Ruff, formatting, and Pyright. The isolated PostgreSQL integration selection `tests/test_bronze_operations.py tests/test_gold.py tests/test_silver.py` passed 15 tests (48 deselected); this preserved local compatibility and quality/acceptance semantics. Live disposable RustFS acceptance verified remote Bronze supporting evidence readback/hash/provenance and remote Silver transformation/quality/accepted evidence. The authenticated browser journey was not repeated. All eight canonical services remained healthy. No migration or dependency was added.

**Limitations and status:** Full remote Gold integration output/reuse and the complete all-remote pipeline were not verified in this closeout; A1 remains valid hybrid acceptance. Failure-injection coverage for all acquisition/evidence cleanup cases is not claimed. S3 formal publication and transfer-only remote direct processing remain unsupported. R03-A supported boundaries verified here are complete; **R03-A is done**. See R03-C for overall R03 status. M16 network-security requirements remain outstanding.

### R03-C — Storage lifecycle closeout (2026-12-16)

Revision `0018_storage_transfers` adds durable project-scoped transfer operations and reservation owner identity. It is applied to the canonical PostgreSQL registry; existing projects, assets, locations, and quota data were preserved. The Python verifier pins nested locked `uv` invocations to `.venv-app`, Pyright uses that same environment, and Ruff formatting remains scoped to tracked source rather than ignored environments and generated artifacts. The Silver optional-value diagnostic and catalog formatting drift were corrected.

Replication uses registered asset UUIDs and verified locations, bounded streams, SHA-256/size checks, backend adapters, and conditional/no-overwrite destination finalization. Local↔local, local→S3, S3→local, and S3→S3 paths are implemented. The destination is verified before its location is registered. Durable operation identity, project/source/destination scope, attempts, integrity and recovery state persist in PostgreSQL. Retry reuses operation identity and is distinguished from resumable transfer. Relocation replicates and registers first, then retires the source only when another verified copy survives. `rclone_remote` remains transfer-only.

Storage recovery exposes dry-run and apply controls for stopped transfer operations, finalized bytes awaiting reconciliation, abandoned reservations, and marked operation-owned materialization directories. Recovery uses operation advisory locks and owner host/process liveness; active and unknown ownership is preserved. It does not remove arbitrary objects based on age. Asset detail shows location verification and authorized replicate/relocate actions; project storage shows transfer and recovery diagnostics.

Actual acceptance used PostgreSQL 17 and the execution-owned labeled SeaweedFS S3-compatible endpoint. The persisted journey retained asset `fc411f96-c638-4e9b-8e5e-43ceb4f6f2df` and SHA-256 `2963ac921885bd9e7562a02f8357b52631ce6be30e956f6017dc5e5af3c18ef8`; transfer IDs `4f061ae2-ff63-4691-a32e-cc1670843f9b`, `620c9753-f590-4327-b952-972afced5c66`, `6fc2ea02-4e47-49ba-966b-c1f06e910efd`, `c2399b49-293a-4693-99af-069fe9196c31`, and `c2ed667a-2f8a-4edb-a4ae-6fb985945aae` persisted `verified`; interrupted operation `e4a54688-45e9-4c9e-9915-f289888b6ba7` was recovered as failed/non-resumable and retried; relocation `ef9330ad-a004-4f20-9a79-59d72234dcd6` completed after destination verification and left seven registered locations across the journey. Conflicting destination bytes were rejected. Reservation dry-run/apply and temporary workspace ownership recovery passed. Cross-project transfer attempts returned 404.

Real authenticated browser acceptance through the canonical asset detail UI retained asset `6fe9c79c-def1-4a7b-8791-70c4ab2bcac6`, SHA-256 `a289aab4fda798c757cad4753ad882cce239bbd73aaf7af2b0cbe9b315659d24`, replication operation `6dbbaacc-5622-4447-ae4a-bd782d157754` (`verified`), and relocation operation `0c3b0730-fd51-494c-ada5-b0448238bbdf` (`completed`). Screenshots are retained under ignored `apps/web/artifacts/storage-lifecycle/`.

**Verification:** Frontend typecheck/lint passed. Final `scripts/verify.py full` with `.venv-app` passed lock check, Ruff, formatting, Pyright, 300 offline tests and 78 PostgreSQL integration tests; the sole skip was the explicitly identified Windows symlink limitation. Combined coverage was 72.9% statements and 61.9% branches. Migration upgrade was explicitly re-applied idempotently at `0018_storage_transfers`. Canonical readiness was rechecked after migration; all eight services were healthy and `/api/v1/ready`, the frontend, Keycloak discovery, and Airflow health returned ready. Supported backend limitations are formal S3 publication and direct processing/publication through `rclone_remote`; S3 transfer/replication is supported through the registered storage adapter. No R04 execution framework or M16 workflow was started. **R03-C and overall R03 are complete.**

### R04-A — Non-blocking execution and bounded concurrency (2026-12-16)

This package is **in progress**. The confirmed async/blocking paths changed here are multipart upload (synchronous database, staging, fsync, registration and finalization inside an async handler) and authenticated permissions/probe, logout, and platform-role assignment routes (synchronous SQLAlchemy calls inside async handlers). These are now synchronous FastAPI handlers and execute in Starlette's bounded worker thread pool. Multipart remains streamed from FastAPI's request-spooled upload in 1 MiB blocks, capped at 100 MB, with the existing transactional quota extension/settlement, operation liveness lock, staged finalization and integrity verification. No custom thread pool or dependency was added.

The engine persists completed/running Bronze processing executions and evidence through existing `processing_executions` records. This implementation adds `application_operations` to preserve project-scoped submissions, deterministic Airflow run IDs, attempt count, execution reference, outputs, and sanitized failures. Authenticated submit, list, status, and safe redispatch APIs use the existing Airflow v2 DAG-run endpoint and private SimpleAuthManager credentials; the dedicated DAG accepts only the persisted operation ID and invokes the registered Bronze CLI. The DAG rechecks registered input state and the project's `bronze_outputs` policy. Project authorization includes the dedicated `project:execute` permission for project administrators and workspace owners/admins. Submission reserves output quota before dispatch. Airflow's `dataris_application` pool has two slots; the DAG allows up to four active runs and the API rejects a fifth with 429. The worker verifies finalized evidence and commits quota settlement with the succeeded operation record. Migration `0020_storage_purposes` is applied to canonical PostgreSQL. Repro on PostgreSQL upgraded to 0019 found SQLSTATE `22001`: the proposed revision string `0020_application_storage_purposes` exceeded the 32-character `version_num` column. The unapplied revision was shortened; the storage-purpose check remains enforced and includes `bronze_outputs`.

Acceptance submitted Bronze work through the authenticated Asset page and API. Four independent 300,000-row synthetic operations completed through deterministic DAG runs; task records show two pairs overlapping: `93efc8…` and `6a2470…` ran 16:36:56.666–16:37:00.261Z and 16:36:56.671–16:37:00.267Z; `951dc2…` and `a58e91…` ran 16:37:00.707–16:37:04.307Z and 16:37:00.707–16:37:04.332Z. A fifth simultaneous submission returned 429. During processing, unrelated status and running-operation requests returned 200 in 7.4 ms and 10.0 ms. Member status and submit access returned 404; repeated dispatch returned 409. All four reservations committed for 8,456–8,457 bytes and their output assets are finalized with full-content verified SHA-256 evidence. Browser completion and refresh screenshots/evidence are under `apps/web/artifacts/r04a/`; application status was also retrieved after an API-service restart.

A controlled storage-policy revocation was run at the same time as an independent valid operation. The revoked-policy task failed from 16:42:12.772085–16:42:12.965453Z; the valid task began 0.7 ms later, completed successfully at 16:42:16.084384Z, and committed its 8,457-byte output. The failure released its reservation (`actual_bytes=NULL`) and persisted `failed`; the successful operation remained `succeeded`. The initial controlled failure exposed a handler bug (`actual_bytes=0` violated `ck_project_storage_reservation_commit_evidence` and rolled back the operation update); the worker was corrected to release with NULL, and the subsequent paired run verified failure isolation and quota release. The test project's output policy was restored after the exercise.

Focused verification used `.venv-app`: the isolated PostgreSQL migration test passed upgrade from 0019, policy/value preservation, invalid-value rejection, repeat upgrade, and no drift; the real Bronze persistence integration passed; seven affected API upload tests passed; changed API Pyright and Ruff/format checks passed; frontend typecheck and lint passed, and the browser acceptance used the production build. A broader filtered PostgreSQL invocation also hit the existing Windows TLS test's `PermissionError` copying its generated CA certificate, followed by a connection timeout in another test; the isolated affected Bronze test passed in a fresh owned database and cleaned it successfully. Airflow execution, task-state, quota, storage, and browser evidence came from the live canonical deployment. Synthetic Bronze quality remains partial/unknown under the configured 1,000-row scan budget; execution success is not a quality acceptance. No FULL verification was run. All eight canonical services are healthy. **R04-A is done; overall R04 is not complete.**

### R04-B — Durable checkpoints and resumable execution (2026-12-16)

This package is **in progress**. Forward-only revision `0021_operation_checkpoints` adds an operation-scoped checkpoint record linked to the existing application operation, attempt number, processing execution, and input asset. It records source SHA-256, configuration identity and processing fingerprint, verified engine stage outcomes, verified output references, eligibility, diagnostics, version, and timestamp. The application-managed Bronze Airflow worker writes `verified_processing_execution` only after the CLI has recorded its successful execution and the input/output asset integrity records have been verified; checkpoint commit precedes quota settlement, and an active logical reservation is retained if settlement fails after that checkpoint. The existing processing fingerprint/evidence verifier governs reuse on retry. Authenticated status and list responses expose the latest checkpoint and prior attempts; the asset page exposes whether a retry can reuse a verified checkpoint.

#### R04-B1 — Recover preserved Bronze operation — complete

The existing interrupted operation `0c27ab6b-53b7-4299-b885-26f537ec644b` was recovered through the authenticated asset page without changing its logical operation identity. Its existing attempt-1 checkpoint and active reservation were used; attempts 2 and 3 had already been persisted as failed during diagnosis, so the successful retry is attempt 4. Attempt-aware Airflow dispatch uses distinct deterministic DagRun IDs while preserving the operation's stable logical run ID. The restricted DAG passed the checkpoint execution ID to the rebuilt engine image, which reused verified processing execution `d29d20d0-361a-48a9-aee0-ab0b693df339`. The single output asset `9bb6f4c1-8fb6-4788-95bb-8eac057ad978` remains valid (8,295 bytes; SHA-256 `245d2fbfaa790c18632c76a1ef8eaf226f603c9f20f0843f7eb2094ec7d24b66`); PostgreSQL contained one matching processing execution and one output asset. Reservation `9945f22f-0688-4055-9a86-153be5f02126` transitioned from active (100,000,000 bytes reserved) to committed (8,295 actual bytes) once. A repeated dispatch returned conflict, retry after success returned conflict, and authenticated cross-project status/retry requests returned not found. The asset page displayed checkpoint, attempt, and final result. Sanitized acceptance details and screenshot are in `docs/evidence/r04-b1-acceptance.json` and `.cache/verify/r04b1/recovered-result.png`.

The actual sign-in failure was a stale DNS resolution in Nginx: the frontend retained the API container's previous Docker address after API replacement, causing the `/api/v1` proxy to return 502. The frontend now resolves the canonical `api` service through Docker DNS with a bounded refresh. The retained Keycloak realm, enabled client, callback URI, users, credentials, and grants were preserved. Browser OIDC sign-in and an authenticated API request succeeded. The Compose project is now explicitly `dataris-public-pilot`; all eight services are healthy and attach to the existing canonical volumes, including the retained Airflow metadata volume. The wrapper's Airflow build path builds the CLI image without running metadata initialization or migrations.

Focused acceptance: PostgreSQL Bronze checkpoint/reuse/invalidation integration passed (1 test); PostgreSQL migration integration passed (1 test); attempt-aware API dispatch and CLI argument checks passed (4 tests); Ruff, format, Pyright, frontend typecheck/lint, and browser acceptance passed. An earlier broader filtered database invocation hit the Windows TLS certificate-copy `PermissionError`; the isolated mandatory Bronze and migration PostgreSQL cases then passed in owned disposable databases with cleanup. No FULL verification was run. At B1 closeout, HTTP byte-range continuation, pagination retry settlement, and authenticated resumable upload remained unimplemented; R04-B2 below completes the first two, while authenticated resumable upload remains R04-B3. Silver/Gold/crawling/package/publication boundaries remain unaudited. **R04-B1 is complete; R04-B remains in progress; overall R04 remains incomplete.**

#### R04-B2 — Durable HTTP and paginated API continuation — complete

Direct HTTP distribution acquisition persists verified staging offsets and partial SHA-256 checkpoints in the existing acquisition record JSONB metadata. A retry validates the configuration identity, staging file size/hash, strong ETag or Last-Modified validator, `206` status, `Content-Range`, returned offset, total length, and identity encoding before appending. Invalid local content is discarded; changed sources and ignored ranges restart from a fresh response; malformed ranges fail without appending. Existing final SHA-256 verification, registered asset reuse, and non-overwriting finalization remain in effect.

Paginated API acquisition commits each raw page before advancing the existing API cursor and acquisition metadata. Its progress records the request fingerprint, pagination mode, committed page asset IDs and checksums, record count, next offset/link, request hashes, attempt identity, and a source consistency declaration. Retry resumes at the stored continuation and uses prior committed page assets without requesting them again. Expired continuation responses fail closed; an operator must change request configuration to start a fresh run. Mutable provider snapshots are not claimed.

Actual controlled loopback HTTP and API interruption tests ran with isolated PostgreSQL 17 and a separate Python process for each continuation. The HTTP transfer checkpointed 1,048,576 of 3,145,732 bytes after the server sent 1,048,704 bytes; the resumed `Range: bytes=1048576-` response transferred exactly 2,097,156 bytes. Final SHA-256 was `729729e037c94cc02a9fb5ea1c669c9a6a55aa114678b45e808ae26fb55496d9`, integrity verified. Tests also covered changed ETag, incorrect Content-Range, ignored Range, corrupted staging bytes, and repeated acquisition reusing the accepted asset. API pages 1 and 2 (two records) were committed before page 3 was interrupted; the next process requested page 3 only. Final output had three unique page assets and three records; the retry sequence was `[1, 2, 3, 3]`, where the repeated page 3 was the interrupted, uncommitted response. A 410 continuation was rejected on the next invocation without replaying prior pages. Sanitized IDs, page checksums, request offsets, and acceptance details are in `docs/evidence/r04-b2-acceptance.json`.

No migration was required; the implementation reuses `acquisitions.response_metadata` and `api_checkpoints`. Focused PostgreSQL acceptance passed both direct acquisition and API pagination integration tests (2 tests); Ruff, formatting, and Pyright passed. Storage boundary verification passed 20 tests with one named Windows symlink limitation; the canonical wrapper reported all eight services healthy. No FULL verification was run. Abrupt process termination that leaves a running acquisition without a failed attempt is not automatically reclaimed; expired next-link continuation requires an explicit fresh request configuration. Authenticated resumable application uploads remain R04-B3. **R04-B2 is complete; R04-B remains in progress; overall R04 remains incomplete.**

#### R04-B3 — Authenticated resumable file upload — in progress

The implementation adds a PostgreSQL upload-session record and authenticated create/status/offset-append/finalize/cancel routes, reuses project quota reservations and managed staging, and wires the Add Data page to retain session identity in `sessionStorage` and resume after the user reselects the file. The selected protocol is an application-owned committed-offset API; it does not claim tus compliance or S3-native multipart continuation. Local staging feeds the existing local or S3 finalizer. Migration `0023_upload_asset_fk` removes the pre-finalization asset FK because the reserved asset identity does not exist until finalization.

The implementation persists expected content identity and stable asset/location IDs, hashes the selected browser file incrementally without whole-file buffering, serializes session mutations, fsyncs before committing an offset, stores a committed-prefix SHA-256, truncates uncommitted tails, and verifies committed bytes before continuation. Finalization retries can reconcile an already verified output and settle the same reservation. `deploy/compose.ps1 backup` and `verify-backup` now capture and check a timestamped recovery set outside the worktree. The protected destination `C:\Users\Win 10\Dataris-backups` passed ACL/capacity/separation checks; set `Dataris-Recovery-20261217T102851Z` passed manifest SHA-256 and both `pg_restore --list` checks. Migration integration passed against isolated PostgreSQL, and canonical PostgreSQL now reports head `0023_upload_asset_fk`. The canonical Compose project remains `dataris-public-pilot`; all eight services are healthy. Frontend typecheck, lint, and production build passed; focused upload boundary tests passed (8), as did focused migration integration (1). Ruff and formatting passed for changed Python files.

An actual authenticated Add Data browser journey exercised interruption after a committed 4 MiB chunk, refresh, reselection, verified continuation at offset 4,194,304, and successful finalization of a 10 MiB synthetic file. Session `2a7f9e42-1f01-4655-ac42-fc39042aa3ea` finalized asset `3b2cf553-4267-4723-8af4-767cf3e1fb1b`; the file SHA-256 was `4be33820e30c09e96c8feef492a7ccad35100e5af86b87cec5ead82bc9738f75`. The resumed request carried the committed offset (remaining bytes 6,291,456), and finalization retry returned the same asset with one asset/location and a single committed 10,485,760-byte quota charge. The browser flow is evidence for authenticated OIDC/API access. Direct resource-token password grant is not enabled for the web client.

R04-B3 acceptance now includes isolated PostgreSQL integration tests through the authenticated application routes, real managed staging, quota reservations, and storage finalization. The suite passed 13 tests, covering persisted session identity/offsets across app reconstruction, conflicting and concurrent offsets, uncommitted-tail truncation, corrupted staging rejection, quota exhaustion, oversized declarations, project authorization, cancellation and release, expiration, and finalization retry after an injected settlement failure. The failure injection is test-local at the existing `settle` boundary; physical finalization completes before the injected error, and retry returns the same verified asset and location with one committed reservation.

A pinned, previously verified RustFS image was provisioned with execution-owned synthetic credentials. The resumable S3 integration passed with a 7,781-byte synthetic payload: session `07b4f9e3-e677-43f0-81c0-f51458ade8a1` committed 2,048 bytes, resumed at offset 2,048 for the remaining 5,733 bytes, and finalized asset `376ecc39-e452-4311-bf01-19a853019983` at one remote registry location. Independent retrieval verified the 7,781-byte object and SHA-256 `e262d815c30c9e2f959dc68d3072d8c57715f9ef67ca309ebabf468ad9a05fd7`; quota settled once at 7,781 bytes with zero reserved bytes, and local temporary staging was removed. The existing S3 workspace integration also passed with these credentials. Detailed sanitized evidence and the negative-case matrix are in `docs/evidence/r04-b3-acceptance.json`.

Focused quota persistence regressions passed (2), as did the workspace integration and all upload integration cases (16 selected combined). Ruff and formatting passed for affected Python files; focused Pyright on the upload test and acquisition implementation passed with zero diagnostics. Repository-wide Pyright continues to report nine existing findings in `test_operations_dispatch.py` and `src/dataris/cli.py`, tracked for R04-C without expanding this task into a typing audit. Canonical `dataris-public-pilot` remains 8/8 healthy; checks were read-only. No FULL verification or browser rerun was performed. **R04-B3 is complete; R04-B and overall R04 remain incomplete.**

Full isolated restoration of recovery set `Dataris-Recovery-20261217T102851Z` remains a mandatory R04-C acceptance requirement; manifest SHA-256 and PostgreSQL archive readability do not establish restore acceptance. **R04-B3 is complete; R04-B and overall R04 remain incomplete.**

### M16 — Data Acquisition

**Objective:** Let authorized users safely register an approved source configuration, acquire bytes, and inspect preserved acquisition evidence.

**Scope:** Minimal source onboarding and project-scoped enablement/configuration, credential references, safe operation submission/status, bounded approved HTTP acquisition through isolated worker policy, quarantine upload session and verified handoff for permitted file formats, provenance/integrity inspection.

**Exclusions:** Open unrestricted crawler, arbitrary private-network fetch, browser automation, universal format extraction, unbounded archives, credentials stored in app DB, new acquisition engine.

**Dependencies:** M14 IAM/audit/operation conventions; M15 canonical identity; enforceable network egress/DNS/redirect controls, quotas, quarantine storage, parser/archive/resource limits, and approved secret handling.

**Deliverable and journey:** An authorized engineer onboards an approved distribution or bounded file, sees safe preflight feedback, submits acquisition, and inspects the registered asset and provenance.

**Security acceptance:** SSRF/DNS rebinding/private/metadata address, redirects, downgrade, byte/decompression/archive bombs, traversal, quotas, cross-project asset reads and secret leakage have negative tests at worker/network/storage boundaries. If controls are unavailable, the feature remains disabled or limited to explicit trusted admins and approved hosts.

**Verification:** Real local protocol and temporary/quarantine filesystem tests; PostgreSQL persistence and idempotency integration; isolation/resource-boundary tests; bounded synthetic data; no live Internet-dependent test in deterministic regression suite.

**Definition of Done:** Source/file bytes are preserved without overwrite, all operations are scoped and auditable, unsafe inputs fail closed, and acquisition provenance resolves through existing engine records.

### M17 — Engineering Studio

**Objective:** Configure and submit repeatable Bronze/Silver/Gold workflows and inspect inputs, outputs and run evidence.

**Scope:** Project-scoped job/configuration version references, submission to existing Airflow/persisted execution paths, run status, safe logs/evidence, bounded retry/cancel requests, engineering-oriented dataset and execution detail.

**Exclusions:** New scheduler, arbitrary Python/code execution, unrestricted SQL console, DAG replacement, exactly-once claims, broad visual pipeline editor.

**Dependencies:** M14 authorization/operations, M15 catalog, M16 approved assets/acquisition; existing Airflow API/CLI boundary review.

**Deliverable and journey:** An engineer selects an authorized registered input, configures an existing supported processing operation, submits it, and follows the persisted execution to outputs.

**Security acceptance:** Recheck policy when workers start; isolate project inputs/outputs and resources; prevent config path/secret injection; logs are redacted and never treated as data acceptance.

**Verification:** End-to-end synthetic permitted dataset through actual engine persistence boundary; authorization and retry/reuse regression tests; Airflow correlation and bounded operation tests; focused PostgreSQL integration.

**Definition of Done:** UI execution links to canonical evidence and outputs, repeats/retries preserve engine semantics, and success remains distinct from quality and acceptance.

### M18 — Quality and Data Products

**Objective:** Enable reviewers and engineers to inspect quality/acceptance evidence and manage usable versioned products and authorized delivery.

**Scope:** Existing quality/acceptance detail and review request workflow; product/version browsing; package build/validation and delivery request/status using existing authorization and publication; delivery retrieval.

**Exclusions:** New quality engine/policy semantics, automatic acceptance, rights inference, public anonymous distribution, destination credential store.

**Dependencies:** M14 IAM/audit, M15 catalog, M17 execution visibility, destination ownership and secret reference policy.

**Deliverable and journey:** A reviewer examines rule-level evidence and decision basis; a permitted engineer registers an accepted version, validates a package, requests scoped delivery, and retrieves status.

**Security acceptance:** Only authorized reviewers can decide; delivery revalidates acceptance, scope, rights policy and destination authority; denied attempts are auditable; signed links/credentials are protected.

**Verification:** Positive/negative policy integration against real PostgreSQL records, package integrity and retrieval checks, reviewer and delivery UI journeys, no unauthorized publication side effect.

**Definition of Done:** Existing engine decisions remain authoritative, product versions are traceable, and delivery authorization cannot be bypassed by UI/API fields.

### M19 — Data Intelligence and Lineage

**Objective:** Present trustworthy metadata, dependencies and lineage to explain how outputs relate to sources and executions.

**Scope:** Authorized lineage traversal over persisted engine identities/evidence; metadata completeness/provenance displays; export or exchange mapping using existing native/PROV/OpenLineage boundaries when useful.

**Exclusions:** Competing lineage registry, mandatory graph database, ontology platform, inferred causal claims, global graph visibility.

**Dependencies:** M15 catalog, M17 execution evidence, M18 products; measured query/performance requirements.

**Deliverable and journey:** A consumer opens a product or asset and follows authorized upstream sources, inputs, processing and quality evidence.

**Security acceptance:** Each edge and node is authorization-filtered; inaccessible nodes do not leak names/counts; exported provenance contains no secrets or protected payloads.

**Verification:** Graph/reference consistency against persisted records, cross-project leakage tests, representative traversal bounds, exchange conformance where implemented.

**Definition of Done:** Shown relationships are evidence-backed, scope-aware and traceable to authoritative records; no parallel lineage truth is introduced.

### M20 — Operations Center

**Objective:** Help operators and teams detect, diagnose and recover real acquisition, processing and delivery failures.

**Scope:** Unified authorized view of current/historical Dataris operation and Airflow task state, failure category, retry/cancel controls, storage/integrity checks, health and retention guidance; basic operational filters.

**Exclusions:** Mock dashboards, new metrics stack, alerting vendor, distributed tracing infrastructure, unsupported availability promises.

**Dependencies:** M14 admin/security, M16 acquisition, M17 runs, M18 delivery; available operational records and retention policy.

**Deliverable and journey:** An operator finds a failed real run, inspects safe diagnostics and evidence, then performs an authorized retry or recovery action.

**Security acceptance:** Admin actions are separately permissioned and audited; credentials/payloads are redacted; status distinguishes scheduler, execution, quality, acceptance and delivery outcomes.

**Verification:** State mapping tests against actual persisted/Airflow records, unauthorized operation controls, recovery regression and UI accessibility.

**Definition of Done:** Every shown status maps to authoritative runtime evidence and permitted recovery operations; no synthetic metrics are presented as live.

### M21 — Team Collaboration

**Objective:** Coordinate project work and review without copying or weakening domain evidence.

**Scope:** Scoped comments, assignments, mentions and in-app notifications on datasets, runs, quality evidence and products; membership-aware search and retention controls.

**Exclusions:** Chat replacement, email delivery until provider/privacy decisions, public sharing, workflow/approval rules that override engine acceptance.

**Dependencies:** M14 identity/audit, M15–M18 stable resource views; notification and retention decisions.

**Deliverable and journey:** A project member assigns a failed run or quality review, discusses it in context, and the assignee sees a scoped notification.

**Security acceptance:** Comment, mention, search, export and notification payloads recheck current membership; removal revokes access; audit and retention are enforced; no resource content is sent to an unapproved channel.

**Verification:** Project isolation, revoked-membership, notification redaction, retention and user journey tests.

**Definition of Done:** Collaboration records reference authoritative resource IDs, remain project-scoped and do not alter acceptance or delivery policy.

### M22 — Data Governance

**Objective:** Add prioritized, evidence-backed stewardship and review workflows needed by real deployments.

**Scope:** Select a small set of operator/user validated needs (for example ownership/contact, classification, retention review, policy acknowledgement), record authority/effective time/evidence, and integrate views with catalog/delivery decisions without silently overriding source constraints.

**Exclusions:** Universal governance ontology, compliance certification claims, automatic legal interpretation, comprehensive policy engine, speculative model of all governance records.

**Dependencies:** M14 IAM/audit, M15 metadata/catalog, M18 delivery boundary, named deployment stakeholders and authoritative policy decisions.

**Deliverable and journey:** A steward records or reviews a scoped governance assertion and a consumer sees its source, authority, status and effect on permitted actions.

**Security acceptance:** Governed fields have explicit visibility/edit permissions and audit; policy conflicts fail closed; governance assertion cannot manufacture a license, acceptance, or authorization absent evidence.

**Verification:** Stakeholder-approved scenarios, provenance/authority validation, conflicting-policy and cross-project tests, migration and export checks.

**Definition of Done:** Only demonstrated governance requirements are modeled, authority and evidence are visible, and operational decisions consume the right canonical policy.

### M23 — Optional AI Engineering Assistant (deferred)

**Objective:** Evaluate a user-controlled assistant for bounded engineering suggestions after core workflows are stable.

**Scope:** If justified and explicitly approved, opt-in help for documentation, configuration explanation, failure diagnosis or mapping suggestions, with human review and links to evidence.

**Exclusions:** Autonomous source access, code execution, authorization/acceptance/delivery decisions, training on customer data by default, mandatory AI dependency.

**Dependencies:** Demonstrated user need; provider, data-processing/retention, deployment, budget and licensing decisions; mature IAM/audit and user consent controls.

**Deliverable and journey:** A user requests a bounded suggestion on an authorized resource, sees its evidence/context and limitations, and accepts or rejects it explicitly.

**Security acceptance:** Minimize/redact context, enforce resource authorization before retrieval and tool use, disclose external processing, protect against prompt injection from data, isolate any tools, log decision metadata without sensitive payload, require human action for every side effect.

**Verification:** Adversarial prompt/data tests, access isolation, provider retention/configuration checks, deterministic policy tests and clear opt-out; no correctness guarantee from model output.

**Definition of Done:** Feature remains optional and disabled until its privacy/security case is approved; suggestions are reviewable and cannot bypass engine authorization.

### M24 — Platform Stabilization

**Objective:** Close material operational, compatibility and security gaps for the supported self-hosted application profile.

**Scope:** Review supported deployment/upgrade/backup/restore, session and key rotation, audit retention, migration compatibility, dependency/image provenance, accessibility/localization, resource bounds, error recovery, documentation and release evidence; address measured defects.

**Exclusions:** Unbounded scale claims, automatic multi-region, certification without an external assessment, unrelated engine redesign, new modules without evidence.

**Dependencies:** Implemented M14–M22 slices and any explicitly approved M23 capability; representative self-hosted pilot and operator feedback.

**Deliverable and journey:** A new operator installs/upgrades/restores a documented supported instance; a team completes the catalog-to-authorized-delivery journey with recovery and audit evidence.

**Security acceptance:** Threat model and exposure gates re-reviewed; restore and cross-project isolation demonstrated; secrets rotation and incident procedures documented; residual risks and tested deployment envelope stated.

**Verification:** FULL verification at closeout, including actual PostgreSQL and migration paths, runtime/package/deployment checks, representative end-to-end authorized data journey, backup/restore drill, accessibility review and platform-specific security checks. Do not hide mandatory infrastructure failures as skips.

**Definition of Done:** Release artifacts and migrations are reproducible, supported upgrade/recovery works on preserved data, critical user journeys and security controls pass, and scope/limitations are explicit in release documentation.
