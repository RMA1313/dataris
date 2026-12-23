# Backend roadmap

This roadmap guides sequential backend implementation on the existing `backend` branch. `BACKLOG.csv` is the canonical task register for IDs, priorities, dependencies, acceptance criteria, status, and frontend contract deliverables. This document defines capability outcomes and execution order; it does not claim acceptance beyond retained evidence.

## Capability outcomes

| Area | Outcome | Current focus and exit condition |
|---|---|---|
| Core stabilization | Reliable, authorized registry and operational workflows | DTR-101 acquisition quota/retry and DTR-121 managed processing remain unresolved; DTR-102 lineage is independently actionable. Keep operational gates closed until their own acceptance passes. |
| Architecture, adapters, and standards | Modular monolith with stable contracts, portable adapters, explicit standards mappings | Preserve Python/PostgreSQL/Airflow/storage stack. DTR-103 is DONE. DTR-104 establishes tested adapter capabilities and limitations. DTR-136 selects and maps a bounded metadata profile using maintained standards. |
| Requirements and discovery | Versioned requirements, source candidates, provenance and coverage | DTR-105 distinguishes unmet from unknown; DTR-117 adds reviewed source/access/license evidence and depends on DTR-105 and DTR-115. |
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

The development baseline is READY. DTR-103 is DONE; its OpenAPI export, generated TypeScript schema, pinned generation procedure, and focused contract evidence remain recorded in `BACKLOG.csv`. DTR-101 is unresolved on acquisition retry/resume accounting and independent Airflow acquisition acceptance. DTR-121 is unresolved on managed processing acceptance. These blockers do not prevent independent work on DTR-102, DTR-104, DTR-136, or DTR-105. Do not reopen completed work without concrete regression evidence or infer acceptance from implementation presence.

## Initial execution queue

One active backend task at a time:

1. **DTR-102 — authorized lineage traversal.** Depends on completed DTR-103 for API contract delivery. Handoff documentation confirms complete lineage graph APIs are absent. Deliver bounded upstream/downstream traversal, deterministic truncation, cycle handling, cross-project authorization, OpenAPI/client updates and synthetic fixtures.
2. **DTR-104 — storage adapter conformance.** Depends on retained R03-A1 processing evidence and completed DTR-103. Establish a capability matrix with independent local and S3-access tests; distinguish provider-specific evidence from general support and state unsupported semantics.
3. **DTR-136 — metadata standards profile and crosswalk.** Depends on DTR-103 and the existing partial `docs/frontend-handoff/STANDARDS_MAPPING.md`. Review maintained standards, select a bounded version/profile, map existing fields, define unknown/extension/identifier behavior, and document compatibility limits with synthetic fixtures. Do not claim conformance without evidence.
4. **DTR-105 — requirements registry and coverage.** Depends on DTR-103. It is independent of DTR-101, DTR-121, storage, and metadata comparison. Version requirements, link evidence and datasets, and distinguish unmet from unknown.

DTR-119 depends on DTR-136. DTR-117 depends on DTR-105 and DTR-115. Keep frontend implementation with its owner; backend tasks provide versioned OpenAPI and reproducible generated-client deliverables. Do not add a new platform, deployment, dependency, branch, worktree, database, container, or environment as part of this plan.
