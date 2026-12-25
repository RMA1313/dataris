# Backend roadmap

This roadmap guides sequential backend implementation on the existing `backend` branch. `BACKLOG.csv` is the canonical task register for IDs, priorities, dependencies, acceptance criteria, status, and frontend contract deliverables. This document defines capability outcomes and execution order; it does not claim acceptance beyond retained evidence.

## Capability outcomes

| Area | Outcome | Current focus and exit condition |
|---|---|---|
| Core stabilization | Reliable, authorized registry and operational workflows | DTR-102 authorized lineage traversal and DTR-101 managed acquisition quota settlement are DONE. DTR-121 remains gated on its separate managed processing acceptance. |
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

The development baseline is READY. DTR-101, DTR-102 and DTR-103 are DONE. DTR-101 isolated runtime evidence now includes durable URL transfer recovery and stale-owner fencing followed by valid-owner recovery, alongside URL/API/crawl, retry, cancellation, duplicate replay, and quota settlement. DTR-121 includes attempt-fenced Gold retry and quota recovery, stable pipeline redispatch, monotonic terminal pipeline state, and finalized project-scoped stage output checks. The canonical API and Airflow execution images now carry matching source identity labels and are healthy; migration-head and Windows verify-full test failures are fixed. DTR-121 remains IN_PROGRESS until live Gold, multi-stage pipeline, failure/retry/recovery, and broader regression acceptance are recorded. DTR-104, DTR-136, and DTR-105 remain dependency-ready.

## Active backend execution

DTR-133 local deployment and CI changes are implemented, but its official supported-runner acceptance remains pending actual GitLab runner execution; do not mark it DONE from local checks. DTR-121 is the active backend task: its DTR-101 and DTR-103 dependencies are DONE, and managed Bronze/Silver output persistence is accepted in retained isolated Airflow evidence. Gold retry fencing and pipeline redispatch implementation are in place, and the canonical API/Airflow services have been activated from the source identified in retained runtime evidence. The remaining DTR-121 work is live Gold API/Airflow output verification and a real pipeline chain/retry/cancellation run. Do not repeat accepted Bronze/Silver or DTR-101 acquisition scenarios.

## Initial execution queue

One active backend task at a time:

1. **DTR-102 — authorized lineage traversal.** DONE. Bounded upstream/downstream traversal, deterministic truncation, cycle protection, project authorization, OpenAPI/client updates and synthetic fixture are delivered.
2. **DTR-104 — storage adapter conformance.** Depends on retained R03-A1 processing evidence and completed DTR-103. Establish a capability matrix with independent local and S3-access tests; distinguish provider-specific evidence from general support and state unsupported semantics.
3. **DTR-136 — metadata standards profile and crosswalk.** DONE for its bounded backlog scope. `docs/frontend-handoff/STANDARDS_MAPPING.md` defines `dataris-catalog/1.0`, maps current records to DCAT 3, DCMI Metadata Terms, PROV-O and Frictionless Table Schema v1.0.0, and documents unknown/extension/identifier behavior and compatibility limits. Synthetic mapping fixture, OpenAPI profile metadata and regenerated client are retained. This is not a runtime standards export/validation implementation or a conformance claim; further operational capabilities require scoped acceptance.
4. **DTR-105 — requirements registry and coverage.** Depends on DTR-103. It is independent of DTR-101, DTR-121, storage, and metadata comparison. Version requirements, link evidence and datasets, and distinguish unmet from unknown.

DTR-119 is DONE against the accepted DTR-136 profile. Its project-scoped completeness and release-comparison APIs retain unknown, unsupported and incomparable states; focused PostgreSQL positive, negative and project-isolation coverage passed, with OpenAPI/client compatibility, Ruff and Pyright checks. DTR-117 remains blocked on DTR-115; do not start it before DTR-115 is satisfied. The next dependency-ready backend task is DTR-114 (depends on DTR-101), followed by DTR-115 (also depends on DTR-101); DTR-101 remains in progress. Keep frontend implementation with its owner; backend tasks provide versioned OpenAPI and reproducible generated-client deliverables. Do not add a new platform, deployment, dependency, branch, worktree, database, container, or environment as part of this plan.

## Catalog and metadata intelligence update

DTR-109 is DONE within its acceptance scope. Discovery now recognizes unique mixed/text SCB-style headers even when labels contain digits, records explicit full or prefix sample coverage, and reports unknown field applicability when no non-null observations are available. The retained synthetic fixture and focused checks are recorded in `BACKLOG.csv`. DTR-119 remains the next dependency-ready backend catalog task; its DTR-136 dependency is satisfied. DTR-117 remains blocked on DTR-115.
