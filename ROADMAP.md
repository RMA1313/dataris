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
| M04 | Acquisition Toolkit | done |
| M05 | Bronze Pipeline | done |
| M06 | Continuous Delivery | done |
| M07 | Airflow Integration | done |
| M08 | Agent Development & CI/CD | done |
| M09 | Representative Source Pilots | done |
| M10 | Scale & Continuous Onboarding | done |
| M11 | Silver Engineering | done |
| M12 | Gold Engineering | in progress |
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
| T08 | Configuration-driven integration of accepted Silver datasets | in progress |

T08 implementation has started with a DuckDB integration worker, constrained join/union configuration, acceptance-bound registered inputs, immutable Parquet output, CLI exposure, and processing fingerprint/lineage evidence. Read-only inspection of the retained pilot registry found global and zonal NASA Silver asset identities `682579ed-6643-42b7-8bbb-5b7a39e4c215` and `e6708653-db3f-4e6f-872f-996dc3cf5770`, respectively, but neither has a persisted Silver acceptance decision. The retained SCB registry has one accepted Silver asset, not a compatible accepted pair. Real accepted multi-input pilot evidence remains open. The PostgreSQL verifier ran 59 tests successfully, but its packaging delivery pilot failed on this Windows host; PostgreSQL-backed T08 persistence tests also remain open. T08 is not accepted.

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
