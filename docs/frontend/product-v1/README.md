# Dataris Product Baseline v1.0 — Frontend Architecture Reference

This directory is the single authoritative frontend product architecture reference for **دیتا ریس (Dataris)** starting from Product Baseline v1.0 (`FP-00` and `FP-01`).

> **Boundary notice:** Existing backend contracts (`docs/frontend-handoff/openapi.json` — 134 paths / 169 operations, OpenAPI `0.1.0`) describe what is **currently documented**. The documents in this folder distinguish **Current Implemented**, **Preview Simulation**, and **Target Architecture**. No backend, database, or OpenAPI modifications are part of this track.

## Index

| File | Purpose |
|---|---|
| [01-product-baseline.md](./01-product-baseline.md) | Product identity, scope boundaries, current vs target state |
| [02-product-principles.md](./02-product-principles.md) | Nine foundational principles (independent assets, reuse-first, isolation) |
| [03-domain-model.md](./03-domain-model.md) | Target conceptual model with 9 Mermaid diagrams |
| [04-capability-map.md](./04-capability-map.md) | Modules M01–M18 overview and capability taxonomy |
| [05-personas-and-experiences.md](./05-personas-and-experiences.md) | 17 personas (R01–R17) and 7 experience profiles (E01–E07) |
| [06-permission-and-visibility-matrix.md](./06-permission-and-visibility-matrix.md) | RBAC, resource scopes, internal vs customer projection rules |
| [07-information-architecture.md](./07-information-architecture.md) | Target navigation for internal org, project, and customer portal |
| [08-data-modalities.md](./08-data-modalities.md) | 12 data modalities with specialized metadata schemas |
| [09-metadata-governance-profile.md](./09-metadata-governance-profile.md) | Dataris Metadata & Governance Profile (7 sections, lifecycle rules) |
| [10-business-workflows.md](./10-business-workflows.md) | Core lifecycles, reuse-before-acquisition, and J01–J28 summary |
| [11-measurement-semantics.md](./11-measurement-semantics.md) | 7 independent measures, formulas, and unknown/unavailable handling |
| [12-current-frontend-audit.md](./12-current-frontend-audit.md) | Verified `apps/web` inventory, versions, and baseline checks |
| [13-api-and-domain-gaps.md](./13-api-and-domain-gaps.md) | OpenAPI contract vs Product Baseline v1.0 gap analysis |
| [14-preview-architecture.md](./14-preview-architecture.md) | Integrated Preview Simulation architecture & isolation guarantees |
| [15-preview-scenario-catalog.md](./15-preview-scenario-catalog.md) | 8 connected business scenarios (A–H) and 22 UI/domain overlays |
| [16-frontend-roadmap.md](./16-frontend-roadmap.md) | Roadmap FP-00 through FP-17 |
| [17-acceptance-and-verification.md](./17-acceptance-and-verification.md) | Acceptance journeys J01–J28 and automated verification strategy |
| [CAPABILITIES.csv](./CAPABILITIES.csv) | Structured capability matrix across M01–M18 (`Mxx-Cxxx` IDs) |
| [FRONTEND_BACKLOG.csv](./FRONTEND_BACKLOG.csv) | Frontend-only backlog (independent of backend `BACKLOG.csv` DTR IDs) |
| [DECISIONS.md](./DECISIONS.md) | Architectural and product decisions log |
| [PROGRESS.md](./PROGRESS.md) | Resumable execution log |
| [FP-00-FP-01-completion-report.md](./FP-00-FP-01-completion-report.md) | Consolidated completion report & interactive guide (created after FP-01) |

## Relationship to Existing Docs

- `BACKLOG.csv` at repo root tracks backend `DTR-*` items and is untouched.
- `docs/frontend-handoff/` remains authoritative for the live backend HTTP contract and existing handoff fixtures.
- `docs/frontend/redesign-completion-report.md` and `wp-*-completion-report.md` remain historical records of earlier work packages (`FE-001`–`FE-035` and the editorial redesign).
