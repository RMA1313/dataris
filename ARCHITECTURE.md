# Architecture

## System shape

Dataris is a modular Python monorepo assembled from established tools, not a new data platform. It must scale operationally to 1,000+ heterogeneous sources through reusable collectors and configuration rather than one-off source code or a custom framework. Projects and sources remain independently configurable; shared operational infrastructure must not make their data or ownership inseparable.

The logical path is source identification and acquisition, preserved raw data, discovery and acceptance, optional Silver transformations, Gold integration and validation, then authorized delivery. Lifecycle stages define evidence and acceptance boundaries, not required task or DAG boundaries. Delivery is an independent capability and can publish an accepted output regardless of which lifecycle stage produced it. T00 covers source and dataset identity, including applicable distribution identity. T10 concerns logical Gold product release; destination-specific delivery authorization and physical transfer remain independent.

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

## Lifecycle

Stages are maturity and evidence boundaries. They may share an execution workflow when that keeps operations simpler.

| Layer | ID | Stage | Acceptance focus |
| --- | --- | --- | --- |
| Bronze | T00 | Identification & Registration | Source and acquisition intent are identified. |
| Bronze | T01 | Acquisition & Preservation | Acquisition outcome, preserved content, and provenance are evidenced. |
| Bronze | T02 | Discovery & Profiling | Contents and limitations are characterized. |
| Bronze | T03 | Metadata & Documentation | Descriptive and operational metadata are recorded. |
| Bronze | T04 | Quality Assessment & Acceptance | Bronze data is assessed against explicit criteria. |
| Silver | T05 | Structural Standardization | Structure and representation are standardized. |
| Silver | T06 | Semantic Harmonization | Meaning and units are aligned where justified. |
| Silver | T07 | Entity & Reference Alignment | Entities and reference values are aligned with evidence. |
| Gold | T08 | Integration & Domain Modeling | Integrated domain products are modeled. |
| Gold | T09 | Integrated Quality & Validation | Integrated products are validated. |
| Gold | T10 | Data Product Release | A product is released with evidence and authorization. |

Delivery is orthogonal to T00–T10. A delivery operation has its own destination, authorization, transfer result, and evidence; it does not advance or substitute for a lifecycle acceptance stage.

## Deferred capabilities

Spark, Iceberg, Redis, Celery, Kubernetes, MinIO, Prometheus, Grafana, Loki, and OpenLineage are deferred until measured requirements justify their operational cost. No custom orchestration, storage engine, crawler framework, transfer engine, or dashboard is planned. Reconsider a deferred capability only against a concrete workload or service-level requirement.
