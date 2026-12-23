# Dataris product and engineering roadmap

This roadmap replaces the forward-looking M14–M24 planning structure. It preserves historical milestone IDs and acceptance evidence in [the historical archive](docs/ROADMAP_HISTORY.md). Status is evidence-based: **complete** means retained acceptance is explicit; **partial** means implemented with material gaps; **gated** means available only behind an unmet operational boundary; **missing** means no accepted implementation; **deferred** means deliberately outside the active plan.

## Product roadmap

| New milestone | Outcome and entry dependency | Status / exit focus |
|---|---|---|
| 1. Core Stabilization | Close active acquisition and lineage slices; establish supported contracts | Partial; M16 and M19 gaps first |
| 2. Architecture & Technology Integration | Stable API contracts and adapters; reuse review for integrations | Partial; no redundant platform |
| 3. Data Requirements & Discovery | Capture needs and discover candidate sources with provenance | Partial; existing crawl is fail-closed |
| 4. Data Catalog & Intelligence | Search, metadata, lineage and evidence in authorized catalog | Partial; catalog exists, lineage traversal outstanding |
| 5. Data Engineering Studio | Configure and inspect supported Bronze/Silver/Gold work | Partial; engine and transformation UI exist; workflow slice outstanding |
| 6. Automation & DataOps | Reliable scheduled, retryable, observable operation paths | Partial; persisted execution exists, operational acceptance open |
| 7. Data Quality & Reliability | Trustworthy quality decisions and recovery evidence | Partial; engine exists; complete SCB/profile and operational gaps |
| 8. Collaboration & Knowledge Management | Workspace collaboration, shared operational knowledge | Missing beyond identity/workspace foundations |
| 9. Data Governance & Data Products | Governed product lifecycle and authorized delivery | Partial/gated; local publication works, managed/S3 publication gated/deferred |
| 10. Production Readiness | Supported secure deployment, upgrade, restore and release | Partial; canonical local deployment accepted, public production not configured |

Milestones are ordered by dependency, but backend slices with stable contracts can proceed independently from frontend consumption. Backend First ownership and frontend change boundaries are defined in [AGENTS.md](AGENTS.md). M23 AI assistant remains deferred.

## Delivery policy

GitHub Issues own execution status; this roadmap owns outcomes and scope. Historical evidence is preserved verbatim in [ROADMAP_HISTORY.md](docs/ROADMAP_HISTORY.md), not treated as a current task list. Existing DTR-101–113 identifiers are retained; expanded scopes are split into new proposed issues. All new issues require triage; no issue has been created. Estimates and release dates are deliberately unassigned until the engineers review scope.

## Active backlog

| ID | Milestone | Owner | Priority | Objective | Dependencies | Acceptance |
|---|---|---|---|---|---|---|
| DTR-101 | 1 | BE | P0 | Managed acquisition quota settlement | M16 | Success, failure and retry settle reservation once; denied request creates no operation. |
| DTR-114 | 1 | BE | P0 | Managed URL and paginated API acceptance | DTR-101 | Actual worker produces verified asset and provenance; pagination and retry bounded. |
| DTR-115 | 1 | BE | P0 | Crawler security and candidate handoff | DTR-101 | DNS pinning, redirect and resource limits verified; selected candidate yields verified asset; gate remains closed until acceptance. |
| DTR-102 | 1 | BE | P1 | Authorized lineage traversal | M19-01 | Bounded upstream/downstream graph, deterministic truncation, cycle and cross-project tests. |
| DTR-103 | 2 | Shared | P0 | Versioned API contract and client | Existing API | Export OpenAPI, auth/CSRF/errors/pagination examples, reproducible TS client and compatibility check. |
| DTR-104 | 2 | BE | P1 | Storage adapter conformance | R03 | Capability matrix and independent local/S3 access tests; unsupported semantics explicit. |
| DTR-116 | 2 | FE | P1 | Application shell and contract integration | DTR-103 | Authenticated project context, error states, FA/EN and deep-link persistence verified. |
| DTR-105 | 3 | BE | P1 | Requirements registry and coverage | DTR-103 | Versioned requirements link to evidence and datasets; unmet and unknown distinct. |
| DTR-117 | 3 | BE | P1 | Discovery review and source assessment | DTR-105, DTR-115 | Candidate review preserves provenance, access and license evidence; no automatic canonical merge. |
| DTR-118 | 3 | FE | P1 | Requirements and discovery workspace | DTR-105, DTR-117 | Create requirement, review candidate and inspect coverage using authorized API. |
| DTR-119 | 4 | BE | P1 | Metadata completeness and version comparison | DTR-103 | Compare compatible releases; missing metadata and incomparable evidence explicit. |
| DTR-106 | 4 | FE | P1 | Catalog intelligence and lineage views | DTR-102, DTR-103, DTR-119 | Search/filter, evidence and graph navigation; inaccessible nodes never displayed. |
| DTR-120 | 4 | BE | P2 | Glossary and impact analysis | DTR-102 | Reviewed terms and bounded downstream impact with provenance; no inferred dependencies. |
| DTR-107 | 5 | FE | P1 | Engineering Studio workflow | DTR-103, DTR-121 | Configure, preview, save and reopen recipes; supported submission and output inspection. |
| DTR-121 | 5 | BE | P0 | Managed processing acceptance | DTR-101, DTR-103 | Bronze/Silver/Gold and pipeline worker runs persist verified outputs; failure and stale ownership cannot settle. |
| DTR-122 | 5 | BE | P1 | Reusable transformation capability gaps | DTR-121 | Approved missing operations have typed config, bounded preview and deterministic output tests. |
| DTR-123 | 5 | FE | P1 | Pipeline configuration and run history | DTR-107, DTR-121 | Validate dependencies, inspect node results, retry eligible failed nodes; no client execution logic. |
| DTR-108 | 6 | BE | P0 | Airflow runtime acceptance | DTR-121 | Current image/DAG dispatch, failure, cancellation and recovery verified in isolated runtime. |
| DTR-124 | 6 | BE | P1 | Scheduled execution | DTR-108 | Persisted schedules dispatch once per occurrence; scoped principal, disable and missed-run policy tested. |
| DTR-125 | 6 | BE | P1 | Operational monitoring and alerts | DTR-108 | Structured redacted logs, operation metrics and actionable failure alerts; bounded retention. |
| DTR-126 | 6 | FE | P1 | Operations center | DTR-108, DTR-124, DTR-125 | Run history, eligible actions, schedule state and failure diagnostics reflect server state. |
| DTR-109 | 7 | BE | P1 | Profiling and quality correctness | DTR-103 | SCB-style header regression, explicit sample coverage and unknown applicability. |
| DTR-127 | 7 | BE | P1 | Data contracts and continuous quality | DTR-109, DTR-124 | Versioned contract binds schema and rules; freshness/drift failures recorded without auto acceptance. |
| DTR-128 | 7 | FE | P1 | Quality and acceptance workspace | DTR-109, DTR-103 | Manage rules, compare evaluations, review evidence and explicit acceptance history. |
| DTR-110 | 8 | BE | P1 | Scoped collaboration and decisions | DTR-103 | Dataset/project discussions, mentions and decision history authorized and audited. |
| DTR-129 | 8 | BE | P2 | Assignments and review workflow | DTR-110 | Owner, reviewer and state transitions persisted; unauthorized transitions denied. |
| DTR-130 | 8 | FE | P1 | Collaboration workspace | DTR-110, DTR-129 | Comments, assignments and review history visible in relevant project context. |
| DTR-131 | 9 | BE | P1 | Governance metadata and policy | DTR-103 | Ownership, rights and retention evidence versioned; publication policy checked server-side. |
| DTR-111 | 9 | BE | P0 | Managed publication acceptance | DTR-108, DTR-131 | Authorization rechecked at dispatch; worker integrity and recovery verified before gate opens. |
| DTR-112 | 9 | BE | P1 | Formal S3 publication | DTR-111, DTR-104 | Authorized endpoint, exclusive publication and readback verified; provider limits documented. |
| DTR-132 | 9 | FE | P1 | Data product lifecycle and delivery | DTR-103, DTR-131 | Product versions, packages, rights and delivery status; gated paths disabled with reason. |
| DTR-113 | 10 | Shared | P0 | Release and production acceptance | DTR-108, DTR-111, DTR-133, DTR-134, DTR-135 | Supported profile passes full verification, upgrade/restore and representative authorized journey. |
| DTR-133 | 10 | BE | P0 | Secure deployment and CI | DTR-103 | HTTPS/OIDC/cookies/ingress, secrets, dependency and migration checks on supported runner. |
| DTR-134 | 10 | BE | P1 | Performance and storage envelope | DTR-104, DTR-108 | Measured throughput, latency, memory and recovery bounds; actual company S3 and mounts only if authorized. |
| DTR-135 | 10 | FE | P1 | Accessibility and release journeys | DTR-106, DTR-107, DTR-128, DTR-132 | Keyboard, RTL/LTR, responsive and authenticated end-to-end checks; no cosmetic redesign prerequisite. |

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

## First iteration

Backend: DTR-103, then DTR-101; DTR-102 next. Frontend: DTR-116 against agreed contracts, then catalog integration as APIs become ready. One active primary issue per engineer. Product lead approves scope and acceptance; engineers estimate and review contracts together. No new platform dependencies without a measured gap. M23 AI remains deferred. S3 production publication and external mount support are conditional on authorized infrastructure; do not claim support without evidence. If excluded from the release profile, record that exclusion explicitly.
