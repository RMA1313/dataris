# Dataris product and engineering roadmap

This roadmap replaces the forward-looking M14–M24 planning structure. Historical milestone IDs and retained acceptance evidence remain in their existing repository records under `docs/evidence/`; no missing archive is assumed. Status is evidence-based: **complete** means retained acceptance is explicit; **partial** means implemented with material gaps; **gated** means available only behind an unmet operational boundary; **missing** means no accepted implementation; **deferred** means deliberately outside the active plan.

## Product roadmap

| New milestone | Outcome and entry dependency | Status / exit focus |
|---|---|---|
| 1. Core Stabilization | Close active acquisition and lineage slices; establish supported contracts | Partial; M16 and M19 gaps first |
| 2. Architecture & Technology Integration | Stable API contracts and adapters; reuse review for integrations | Partial; no redundant platform |
| 3. Data Requirements & Discovery | Capture needs and discover candidate sources with provenance | Partial; existing crawl is fail-closed |
| 4. Data Catalog, Metadata & Semantic Intelligence | Search, standards-based metadata, bounded lineage, glossary and reviewed reference data in the authorized catalog | Partial; catalog exists, complete lineage traversal and metadata standards profile outstanding |
| 5. Data Engineering Studio | Configure and inspect supported Bronze/Silver/Gold work | Partial; engine and transformation UI exist; workflow slice outstanding |
| 6. Automation & DataOps | Reliable scheduled, retryable, observable operation paths | Partial; persisted execution exists, operational acceptance open |
| 7. Data Quality & Reliability | Trustworthy quality decisions and recovery evidence | Partial; engine exists; complete SCB/profile and operational gaps |
| 8. Collaboration & Knowledge Management | Workspace collaboration, shared operational knowledge | Missing beyond identity/workspace foundations |
| 9. Data Governance & Data Products | Governed product lifecycle and authorized delivery | Partial/gated; local publication works, managed/S3 publication gated/deferred |
| 10. Production Readiness | Supported secure deployment, upgrade, restore and release | Partial; canonical local deployment accepted, public production not configured |

Milestones are ordered by dependency, but backend slices with stable contracts can proceed independently from frontend consumption. Backend First ownership and frontend change boundaries are defined in [AGENTS.md](AGENTS.md). M23 AI assistant remains deferred.

## Delivery policy

BACKLOG.csv is the canonical task list, including dependency, acceptance, status, and frontend contract deliverables; this roadmap owns outcomes, ordering, and scope. Retained evidence remains in `docs/evidence/` and is not rewritten as task status. Existing DTR identifiers are retained; DTR-136 is the only added task because the existing metadata completeness task does not select or map a metadata standards profile. No issue creation or acceptance is implied. Estimates and release dates remain unassigned pending engineering review.

## Active backlog

`BACKLOG.csv` is the authoritative task register. It preserves all existing DTR identifiers and adds one standards-profile task (DTR-136) to close a documented gap without duplicating metadata completeness/comparison work. Every task has an owner area, priority, predecessor(s), acceptance criteria, status, and a frontend contract deliverable. The task register is ordered by dependency rather than by milestone number.

The named milestones cover core stabilization; architecture, adapters and standards; requirements and discovery; catalog and metadata intelligence; semantic intelligence and reference data; data engineering; quality and reliability; automation and DataOps; collaboration and knowledge management; governance and data products; and production readiness. Detailed scope and exit criteria are represented by the tasks mapped to each milestone in BACKLOG.csv.

## Build vs. Integrate assessment

| Gap / candidate | Decision | Cost and maintenance assessment |
|---|---|---|
| Apache NiFi for acquisition | Do not adopt now; revisit only for demonstrated continuous routing, back-pressure, or multi-system flow needs that exceed current collectors and Airflow. | NiFi supplies a broad stateful flow platform with processors, provenance, queues and a separate operational/security surface. Current batch/API/file acquisition has accepted Dataris paths; adding NiFi would duplicate runtime and provenance responsibilities without a proven cost reduction. [Official NiFi overview](https://nifi.apache.org/docs/nifi-docs/html/overview.html) and [user guide](https://nifi.apache.org/docs/nifi-docs/html/user-guide.html). |
| Airbyte connectors | Do not adopt as a platform by default. Assess a specific connector when a named source cannot be maintained economically through reusable Dataris collectors. | Airbyte has a connector catalog and API, but introduces its own service, sync/job and credential model. Its benefit depends on source coverage and operating profile; there is no approved source demand to justify it now. [Connector docs](https://docs.airbyte.com/integrations) and [API docs](https://docs.airbyte.com/developers/api-documentation). |
| Pandera for data quality | Defer adoption; use only if typed dataframe validation becomes a repeated need across supported dataframe backends. | Pandera can express dataframe schemas/checks across dataframe libraries, but Dataris already has JSON Schema configuration and an engine-owned quality contract. Introducing it without a concrete duplicated rule set increases translation and dependency burden. [Pandera docs](https://pandera.readthedocs.io/en/stable/). |
| Profiling libraries | Keep the current profiler and fix demonstrated gaps. Do not adopt a report-oriented library as quality authority. | Profiling reports can accelerate exploration, but are not an operational acceptance contract. YData Profiling documents dataframe-oriented EDA; its current docs note pandas/numpy basis and conversion needs for other frameworks. Evaluate only against a named profile output gap and maintenance/license review. [YData Profiling docs](https://docs.profiling.ydata.ai/latest/). |
| Polars | No replacement. Consider an isolated benchmark for a measured memory/throughput bottleneck in a specific transformation. | Its lazy query optimizer may reduce work, but migrating existing DuckDB/PyArrow and processing paths would add conversion and semantics work absent workload evidence. [Polars lazy API](https://docs.pola.rs/user-guide/concepts/lazy-api/). |
| RapidFuzz | Candidate for a bounded fuzzy candidate-ranking enhancement if measured registry/discovery cases need string similarity. | It offers optimized string scoring and batch extraction, but remains suggestion-only: it must not change canonical identity or auto-merge records. Adoption requires a representative synthetic benchmark and threshold/normalization decision. [RapidFuzz process docs](https://rapidfuzz.github.io/RapidFuzz/Usage/process.html). |
| Splink | Defer until a product owner supplies a multi-field entity-resolution use case and review process. | Probabilistic linkage can support deduplication/linking on multiple fields, but requires model configuration, explainability and human review policy beyond current deterministic registry identity rules. [Splink project documentation](https://github.com/moj-analytical-services/splink). |
| React Flow | Defer. Existing engineering workflow is configure-submit-inspect; visual graph editing is not an approved requirement. | React Flow provides a node/edge canvas, but it does not supply Dataris pipeline semantics, validation, persistence or execution. Adoption is only justified if users approve graph authoring and the server contract is defined. [React Flow docs](https://reactflow.dev/learn/concepts/building-a-flow). |
| Generated TypeScript API client | Recommend generated client from the versioned OpenAPI document after DTR-103 stabilizes operation names and schemas. Keep generated output reproducible and out of hand-edited source. | This directly reduces contract drift and duplicate type maintenance for parallel FE/BE work. Select a generator and settings in DTR-103; check generated diff and representative auth/error/pagination behavior. [OpenAPI Generator TypeScript Fetch](https://openapi-generator.tech/docs/generators/typescript-fetch/). |

Candidate adoption remains subject to project licensing, security, compatibility, and maintenance review. This assessment authorizes no dependency addition or platform deployment.

## Backend plan

See [BACKEND_ROADMAP.md](BACKEND_ROADMAP.md) for backend scope, dependency-aware execution order, and unresolved acceptance gates. `BACKLOG.csv` remains the canonical task and frontend contract register.
