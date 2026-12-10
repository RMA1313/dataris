# Architecture

## System shape

Dataris is a modular Python monorepo assembled from established tools, not a new data platform. It must scale operationally to 1,000+ heterogeneous sources through reusable collectors and configuration rather than one-off source code or a custom framework. Projects and sources remain independently configurable; shared operational infrastructure must not make their data or ownership inseparable.

The logical path is source identification and acquisition, preserved raw data, discovery and acceptance, optional Silver transformations, Gold integration and validation, then authorized delivery. Lifecycle stages define evidence and acceptance boundaries, not required task or DAG boundaries. Delivery is an independent capability and can publish any accepted, versioned Bronze, Silver, or Gold artifact or package. It does not require a project-scoped Gold data product. T00 covers source and dataset identity, including applicable distribution identity. T10 concerns logical Gold product release; destination-specific delivery authorization and physical transfer remain independent.

## Responsibilities and selected technologies

| Concern | Responsibility and choice |
| --- | --- |
| Configuration and contracts | YAML configuration under Git control; JSON Schema for machine-validated contracts. |
| Orchestration | Apache Airflow schedules and observes workflows. Collectors and processing components do not import or depend on Airflow. |
| Operational state | PostgreSQL. Airflow metadata and Dataris operational state use separate databases or schemas, roles, and ownership boundaries; neither is the data lake. |
| Acquisition | Prefer direct HTTP with maintained HTTP libraries for straightforward sources; use `dlt` for suitable incremental APIs, Scrapy for crawling, and Playwright only where browser execution is necessary. Acquisition preserves source responses/artifacts and records provenance. |
| Processing | Polars, DuckDB, and PyArrow provide interoperable tabular processing and columnar IO. Use Parquet with Zstandard where suitable; retain original formats when transformation is not warranted. |
| Storage | `pathlib` and configurable locations support local storage. Data layout is independent of orchestration and lifecycle code. Storage adapters must not make local paths or a single vendor mandatory. |
| Delivery | `rclone` provides transfer to local destinations and client-owned S3. Delivery configuration, authorization, and credentials belong to the owning project; transfer is independent of processing stage. |
| Engineering and deployment | `uv`, pytest, Ruff, GitLab CI/CD, and Docker Compose support development and deployment. Compose is a deployment convenience, not an application dependency. |
| Development assistance | Codex can help build and maintain collectors. Routine scheduled execution remains deterministic and does not require an AI agent. |
| Observability and evidence | Standard Python logging, Airflow's native monitoring, and portable provenance records. Do not introduce a separate monitoring platform without demonstrated need. |

Selected tools are options by workload, not mandatory core dependencies. Add dependencies and services only when an active implementation needs them. Choose the Python version when runtime implementation begins, based on verified compatibility across required libraries and deployment targets; do not choose by novelty.

## Data and execution boundaries

- Collectors accept explicit configuration and emit preserved source artifacts plus provenance. They are reusable across projects and callable without Airflow.
- Airflow owns scheduling, retries, dependency coordination, and execution visibility, not collector logic or data semantics.
- Processing reads versioned or otherwise identifiable inputs and writes to configured locations. Each run should be repeatable from recorded inputs, code, and configuration; retries must not create ambiguous duplicate outputs.
- Storage locations, project configuration, and delivery destinations are independently configurable. A source, project, lifecycle stage, and destination must not be coupled by hidden defaults.
- Acceptance and release decisions consume evidence. Execution completion alone does not certify quality, readiness, compliance, or permission to deliver.
- Provenance should remain portable and useful outside a particular orchestration or vendor service.
- Logical dataset and asset identities are independent of physical storage locations. Support multiple storage roots and verified asset relocation by design.
- Process close to the data. Reuse unchanged, valid outputs; make processing incremental and dependency-aware.
- Protect original source content from modification or silent replacement.
- Bound concurrency, memory, storage use, and source request rates. Increase scale progressively based on representative workload measurements.
- Deliver accepted outputs independently to multiple authorized destinations, including local archives and client-owned S3. Delivery packages must be consumable without Dataris, Airflow, or operational databases.

## Canonical domain model

This is a conceptual model, not a table layout. Relationships describe allowed links; they do not imply shared ownership or authorization.

| Concept | Identity and responsibility | Relationships and scope |
| --- | --- | --- |
| Publisher | Organization or agent responsible for publishing; stable internal ID, optional namespaced external IDs. | One publisher can operate many sources; publisher identity may be unknown. |
| Source | Publisher's access point or publication context; stable internal ID independent of URL/title. | One source can publish multiple datasets; URLs and titles are mutable aliases/metadata. |
| Collector / version | Reusable acquisition logic and an immutable identifiable code version. | A collector can serve many sources; a source can use multiple collector versions. Configuration is source/run scoped. |
| Dataset | Logical, versioned body of data, aligned with DCAT `Dataset`; stable internal ID and optional publisher IDs. | A source may publish many datasets; one dataset may be referenced by multiple sources/projects. |
| Release / snapshot | Publisher-issued release is an externally evidenced version; observed snapshot is an internally recorded state when no publisher release is asserted. | Both belong to a dataset. Never infer a publisher release or historical time from observation. |
| Distribution | A representation/access option for a dataset or release, aligned with DCAT `Distribution`; stable internal ID. | A dataset/release can have multiple formats, endpoints, or distributions. A changed URL is not by itself a new dataset. |
| Acquisition | One event/attempt to retrieve a distribution or source, with outcome and provenance. | Many acquisitions can observe the same release and assets; retries are distinct events. |
| Asset | Logical preserved artifact with stable internal ID, provenance, and optional verified fingerprint. | Acquisitions can refer to assets; identical bytes do not imply identical assets. |
| Asset location | A physical location/replica for an asset, with observed integrity/availability state. | One asset can have multiple locations. Verified relocation changes locations, not asset ID. Missing, deleted, and corrupted are distinct states. |
| Processing run / evidence | Run is an execution attempt; evidence records inputs, code/config version, outputs, and outcome, using PROV-O Entity/Activity/Agent concepts. | Many attempts can target one logical output identity. Retry preserves run history; output reuse/upsert policy is implementation-specific. |
| Project | Consumer boundary for requirements, permissions, semantic models, and delivery policies. | Many projects may reference shared datasets, collectors, and assets without sharing access rights. |
| Data product | Project-scoped logical output and its version/release evidence. | Built from identified inputs and processing runs; distinct from a run attempt. |
| Delivery destination | Project-controlled endpoint/configuration and authorization boundary. | A product can target multiple destinations; destinations may serve multiple products subject to authorization. |
| Delivery attempt / receipt | Attempt is one transfer execution; receipt is destination evidence/acknowledgment. | Retries create attempts, not new products; each attempt may have zero or more receipts. |

One-to-many and many-to-many links above are conceptual associations; implementations may represent them with association records when needed. External IDs are `(scheme, value)` pairs, scoped to their assigning authority and entity kind. Missing IDs remain missing. Human aliases aid discovery and can change. Conflicting records are reconciled only with explicit evidence: retain the chosen canonical ID, record aliases and provenance, and mark merged IDs as superseded redirects; never fuzzy-merge. A correction or replacement is supersession, not deletion of identity history.

Internal IDs use RFC 9562 UUIDv7 generated by the standard library where supported; retain them permanently. UUIDv7 is time-sortable, but its timestamp is ID-generation time, not source publication or event time. UUIDv4 from the same standard library is an acceptable fallback where UUIDv7 is unavailable. External IDs and aliases are separate fields. Names, URLs, filenames, paths, project names, and content hashes never define logical identity.

Identity distinctions: dataset = logical collection; publisher release = publisher-asserted version; snapshot = internally observed state; distribution = representation/access route; acquisition = retrieval event; asset = logical artifact; location = physical replica; fingerprint = evidence about bytes. Reacquiring identical bytes does not create a release or asset automatically. Different logical assets may share a fingerprint. Relocation preserves asset identity only when verified against recorded integrity evidence. Shared identity grants no access or redistribution permission.

The machine-readable identity envelope is [schemas/identity.schema.json](schemas/identity.schema.json). It is intentionally not a schema for the entities above.

## Storage, assets, and integrity

Storage roots are independent, secret-free configuration records with stable UUIDs, type, role, configured root, optional environment-variable name and fallback URI, read/write policy, minimum free-space threshold, optional capacity limit, availability requirement, and optional access-boundary reference. For filesystem storage, the selected configured or resolved root must be an absolute filesystem path. Resolve a named environment variable when it is present and non-empty; otherwise use the configured fallback URI, then the configured URI. Environment values and fallback values are locations, never credentials. For object storage, a root is an S3 bucket URI with an optional prefix (`s3://bucket` or `s3://bucket/prefix`). Object-storage configuration does not embed keys or tokens. Temporary workspace and output roots can be configured independently. Schema shape does not establish root reachability, capacity, runtime access, or authorization; implementations must check these before use. Processing directly against object storage remains workload-dependent.

A logical asset has its own canonical UUID independent of its SHA-256 fingerprint and physical locations. Records may reference dataset, release, snapshot, and acquisition identities; role; original filename and media type when known; byte size; integrity evidence; provenance; and parent/input assets. Distinct assets may have identical bytes. An original archive remains a distinct asset from its extracted members, which link to the archive as parent. Changed original content is preserved as a new asset record rather than silently replacing a prior asset.

SHA-256 is the required full-content fingerprint for every verified asset. Computing it identifies the bytes observed; it does not establish agreement with a publisher. Preserve publisher-provided expected checksums and expected size separately. Runtime must compare every available expected checksum and expected size with the independently observed full-content fingerprint and byte size, and treat a mismatch as a failed integrity check. A verified integrity claim requires full-content observed SHA-256, observed byte size, verification time, and evidence reference. A partial or interrupted acquisition remains staging or incomplete and cannot be represented as a finalized preserved asset. Hashing and verification must stream in bounded memory; filenames, timestamps, and HTTP or S3 ETags are not full-content SHA-256 evidence.

Asset-location records identify an asset, storage root, and managed relative path, along with current availability (`available`, `missing`, `inaccessible`, or `deleted`) and integrity status (`verified`, `unverified`, or `corrupted`). Managed filesystem paths use `/` separators and non-empty file segments; they reject absolute or drive-qualified paths, `.` and `..` segments, backslashes, repeated separators, control characters, whitespace-only paths, ambiguous leading/trailing segment whitespace or trailing dots, and directory-only paths. Nested paths and Unicode names are valid. This convention applies only to managed asset paths, not arbitrary publisher filenames or remote object keys. Schema validation describes path shape and does not guarantee filesystem security: runtime must enforce root containment, symlink handling, platform-specific restrictions, normalization, and authorization.

Location verification evidence records the latest known verification observation (timestamp, evidence reference, observed SHA-256, and byte size). A corrupted replica may retain such evidence to explain the finding. Availability and current integrity status are independent of historical verification evidence: becoming unavailable does not erase the last observation. Verification evidence is not a monitoring or history engine. Multiple replicas for one logical asset must be checked for consistency against the asset's fingerprint and size; disagreement is a corruption finding and must not silently alter the logical asset. Self-references and relationships (including extracted-asset parent links) require runtime validation for existence, correct entity kind, and allowed graph semantics. The schema validates link shape only.

Multiple verified locations can refer to one logical asset; verified copy or relocation adds or changes a location while preserving the asset UUID. Portable packages refer to logical asset IDs and provenance, never machine-specific absolute paths.

Preserved inputs are read-only to processing. Writes use configurable temporary storage, check capacity before expensive work, and publish completed files safely. Same-filesystem atomic publication differs from cross-filesystem copying; cross-filesystem copies require verification before location status is changed. Interrupted staging writes are identifiable and cleaned up under explicit policy. Concurrent writes to the same destination require conflict handling rather than silent replacement. Deletion and retention are explicit policy decisions with evidence. Object-store operations have their own semantics; multi-object S3 publication is not atomic. These are behavioral requirements, not implemented storage operations or a storage engine. Detailed acquisition and remote delivery contracts remain M00-T06 and M00-T13.

The storage, logical asset, and asset-location schemas under `schemas/` define Draft 2020-12 record shapes and use local references to canonical UUID and SHA-256 definitions. Fixture validation is structural; it does not verify checksum or byte-size match, cross-record reference existence, self-references, relationship semantics, filesystem security, capacity, current availability, acquisition completeness, replica consistency, or authorization. Those checks belong to runtime implementation and evidence-based operational policy.

## Source, collector, and project configuration

Version-controlled source, collector, and project configuration is defined by the Draft 2020-12 schemas in `schemas/`. Each entity carries `contract_version: "1.0"` and reuses the canonical identity definitions. Configuration records describe intent; cursors, acquisition history, runtime health, and execution state belong in operational state. Structural validation does not establish cross-record reference existence, schedule validity, runtime capability, or authorization.

Sources may be registered with incomplete publication metadata and may refer to datasets/distributions later discovered at acquisition time. Collector versions identify immutable implementations; project references select shared sources/datasets without changing their identity or acquisition policy. Source-specific acquisition configuration and state remain separate when credentials, scope, or settings differ. Secrets are represented only by references, with environment-specific resolution outside committed configuration. These schemas reject unknown core properties; collector extension values remain constrained by the collector's declared schema, and unsupported contract versions require an explicit schema update.

## Lifecycle

Stages are maturity and evidence boundaries, not mandatory task or DAG boundaries. One execution may support several stages. Preserve original source content and assessment history. Each assessment identifies a versioned subject, stage, applicability, scope, policy and evidence; reassess when relevant subject, configuration, evidence, contract, or policy changes. No dataset must progress to Gold. Support tabular, document, graph, geospatial, scientific, and other data families.

| Layer | Stage | Purpose |
| --- | --- | --- |
| Bronze | T00 — Identification & Registration | Record source, dataset, and applicable distribution identities. |
| Bronze | T01 — Acquisition & Preservation | Acquire and preserve original content with acquisition evidence. |
| Bronze | T02 — Discovery & Profiling | Characterize content, format, scope, and limitations. |
| Bronze | T03 — Metadata & Documentation | Record required descriptive and operational metadata. |
| Bronze | T04 — Quality Assessment & Acceptance | Assess the identified preserved version against Bronze requirements and policy. |
| Silver | T05 — Structural Standardization | Standardize applicable structure and representation. |
| Silver | T06 — Semantic Harmonization | Harmonize applicable meanings and units. |
| Silver | T07 — Entity & Reference Alignment | Align applicable entities and references with evidence. |
| Gold | T08 — Integration & Domain Modeling | Model a project/domain product from accepted inputs. |
| Gold | T09 — Integrated Quality & Validation | Validate integrated output against project requirements. |
| Gold | T10 — Data Product Release | Record a versioned logical Gold release with evidence. |

Keep independent status dimensions: execution (`not_started`, `running`, `succeeded`, `failed`, `cancelled`); applicability (`applicable`, `not_applicable`); stage result (`pass`, `pass_with_limitations`, `fail`, `unknown`); layer decision (`not_assessed`, `blocked`, `rejected`, `conditionally_accepted`, `accepted`); requirement coverage (`not_assessed`, `complete`, `incomplete`, `unknown`); license/redistribution (`permitted`, `prohibited`, `restricted`, `unknown`); delivery authorization (`authorized`, `not_authorized`, `unknown`); and delivery execution (`not_started`, `running`, `succeeded`, `failed`, `cancelled`). Missing evidence is not pass; unknown is not pass; skipped or unevaluated requirements are not covered; non-applicability requires justification. Execution success does not imply assessment success.

Shared acceptance rules: evaluate relevant versioned data against applicable requirements, evidence, and policy. Blocking violations prevent acceptance; limitations are non-blocking only when policy allows and mandatory criteria remain satisfied. Conditional acceptance must be scoped, justified, evidence-backed, and policy-authorized. Intrinsic readiness differs from project fitness. Assessment evidence cannot silently qualify another release or processing configuration. Preserve originals; a readable download alone does not establish Bronze acceptance, and blocked or unavailable acquisition cannot receive ordinary Bronze acceptance.

Delivery is orthogonal to T00–T10. Any accepted, versioned Bronze, Silver, or Gold output may be considered for delivery. Unknown license information is not permission. Destination ownership and authorization must be verified before transfer. A delivery operation has its own destination, authorization, transfer result, and evidence; a failed delivery does not invalidate data acceptance, and delivery does not advance or substitute for a lifecycle stage.

The lifecycle assessment and layer acceptance schemas validate record shape and vocabularies only. Runtime semantic enforcement must validate evidence existence and scope, upstream acceptance, applicability evaluation, mandatory requirement coverage, blocking/non-blocking policy, conditional acceptance authority, reassessment triggers, preservation restrictions, license rights, destination ownership/authorization, and independent execution/delivery outcomes. Detailed quality, delivery, execution, and processing fingerprint contracts are deferred to M00-T11, M00-T13, M00-T14, and M00-T12 respectively.

## Deferred capabilities

Spark, Iceberg, Redis, Celery, Kubernetes, MinIO, Prometheus, Grafana, Loki, and OpenLineage are deferred until measured requirements justify their operational cost. No custom orchestration, storage engine, crawler framework, transfer engine, or dashboard is planned. Reconsider a deferred capability only against a concrete workload or service-level requirement.
