# Backend roadmap

This roadmap guides sequential backend implementation on the existing `backend` branch. `BACKLOG.csv` is the canonical task register for IDs, priorities, dependencies, acceptance criteria, status, and frontend contract deliverables. This document defines capability outcomes and execution order; it does not claim acceptance beyond retained evidence.

## Capability outcomes

| Area | Outcome | Current focus and exit condition |
|---|---|---|
| Core stabilization | Reliable, authorized registry and operational workflows | DTR-102 authorized lineage traversal is DONE. DTR-101 now has a verifier-owned HTTP fixture, but actual managed Airflow acquisition and quota/ownership settlement remain unverified: Docker's 1,006.9 GB data disk has only 5.7 MB free while host C: has 116.4 GB free. The stale image rebuild failed before tasks started. DTR-121 also remains unresolved. Keep their operational gates closed until acceptance passes. |
| Architecture, adapters, and standards | Modular monolith with stable contracts, portable adapters, explicit standards mappings | Preserve Python/PostgreSQL/Airflow/storage stack. DTR-103 is DONE. DTR-104 establishes tested adapter capabilities and limitations. DTR-136 selects and maps a bounded metadata profile using maintained standards. |
| Requirements and discovery | Versioned requirements, source candidates, provenance and coverage | DTR-105 delivers versioned project requirements, dataset mappings and reviewed coverage states; DTR-117 adds source candidate/access/license review and depends on DTR-105 and DTR-115. |
| Catalog and metadata intelligence | Authorized search, metadata completeness, comparison and evidence | DTR-119 builds on DTR-136. DTR-106 consumes accepted APIs and preserves authorization boundaries. |
| Semantic intelligence and reference data | Reviewed terms, mappings and reference datasets with provenance | DTR-120 provides bounded impact analysis; future mappings remain suggestion/review based and never silently merge canonical identity. |
| Acquisition and connectors | Incremental, idempotent reusable collectors separated from Airflow and delivery | DTR-101, DTR-114 and DTR-115 retain retry, security, licensing and operational acceptance gates. No connector platform without a demonstrated source need. |
| Data engineering | Reproducible Bronze/Silver/Gold processing and inspectable workflows | DTR-121 closes managed execution acceptance before DTR-122 transformation gaps or frontend workflow consumption. |
| Quality and reliability | Explicit quality, coverage, recovery and acceptance outcomes | DTR-109 and DTR-127 record deterministic evaluations and contract/freshness failures without equating execution success with acceptance. |
| Automation and DataOps | Reliable schedules, retries, recovery and redacted observability | DTR-108 depends on DTR-121; DTR-124/125 provide schedule and operational behavior before DTR-126 integration. |
| Collaboration and knowledge management | Scoped discussions, decisions, assignments and review history | DTR-110 then DTR-129; enforce project authorization and audit state transitions. |
| Governance and data products | Versioned rights/ownership/retention and authorized publication | DTR-131 precedes DTR-111; formal S3 delivery DTR-112 is conditional on authorized infrastructure and DTR-104 capability evidence. |
| Production readiness | Supported secure release, measured operating envelope, upgrade and restore | DTR-133/134/135 feed DTR-113. No public-production claim without supported-profile acceptance. |

## Baseline and blockers

The development baseline is READY. DTR-102 and DTR-103 are DONE; OpenAPI export, generated TypeScript schema, PostgreSQL lineage evidence and handoff updates are recorded in `BACKLOG.csv`. DTR-101 direct HTTP retry/resume and accounting assertions pass. Its isolated verifier now creates the controlled download, Range/ETag, paginated API and crawl fixture and wires a private-network-only resolver to actual task processes. Actual managed URL/API/crawl DAG execution and quota/ownership evidence remain unverified: Docker's 1,006.9 GB data disk had 5.7 MB available (100% used) while host C: had 116.4 GB free; the source-identified Airflow image rebuild failed before database startup. Safe Dataris-only recovery could not reclaim sufficient space. At least 4.28 GB more headroom is needed for the 4.32 GB replacement image, with transient build space potentially higher; resume after safely freeing or expanding at least 5 GB in Docker storage without removing persistent volumes or shared resources. DTR-101 remains IN_PROGRESS. DTR-121 is unresolved on managed processing acceptance. These blockers do not prevent independent work on DTR-104, DTR-136, or DTR-105. Do not reopen completed work without concrete regression evidence or infer acceptance from implementation presence.

## Initial execution queue

One active backend task at a time:

1. **DTR-102 — authorized lineage traversal.** DONE. Bounded upstream/downstream traversal, deterministic truncation, cycle protection, project authorization, OpenAPI/client updates and synthetic fixture are delivered.
2. **DTR-104 — storage adapter conformance.** Depends on retained R03-A1 processing evidence and completed DTR-103. Establish a capability matrix with independent local and S3-access tests; distinguish provider-specific evidence from general support and state unsupported semantics.
3. **DTR-136 — metadata standards profile and crosswalk.** DONE for its bounded backlog scope. `docs/frontend-handoff/STANDARDS_MAPPING.md` defines `dataris-catalog/1.0`, maps current records to DCAT 3, DCMI Metadata Terms, PROV-O and Frictionless Table Schema v1.0.0, and documents unknown/extension/identifier behavior and compatibility limits. Synthetic mapping fixture, OpenAPI profile metadata and regenerated client are retained. This is not a runtime standards export/validation implementation or a conformance claim; further operational capabilities require scoped acceptance.
4. **DTR-105 — requirements registry and coverage.** Depends on DTR-103. It is independent of DTR-101, DTR-121, storage, and metadata comparison. Version requirements, link evidence and datasets, and distinguish unmet from unknown.

DTR-119 is DONE against the accepted DTR-136 profile. Its project-scoped completeness and release-comparison APIs retain unknown, unsupported and incomparable states; focused PostgreSQL positive, negative and project-isolation coverage passed, with OpenAPI/client compatibility, Ruff and Pyright checks. DTR-117 remains blocked on DTR-115; do not start it before DTR-115 is satisfied. The next dependency-ready backend task is DTR-114 (depends on DTR-101), followed by DTR-115 (also depends on DTR-101); DTR-101 remains in progress. Keep frontend implementation with its owner; backend tasks provide versioned OpenAPI and reproducible generated-client deliverables. Do not add a new platform, deployment, dependency, branch, worktree, database, container, or environment as part of this plan.

## Catalog and metadata intelligence update

DTR-109 is DONE within its acceptance scope. Discovery now recognizes unique mixed/text SCB-style headers even when labels contain digits, records explicit full or prefix sample coverage, and reports unknown field applicability when no non-null observations are available. The retained synthetic fixture and focused checks are recorded in `BACKLOG.csv`. DTR-119 remains the next dependency-ready backend catalog task; its DTR-136 dependency is satisfied. DTR-117 remains blocked on DTR-115.
