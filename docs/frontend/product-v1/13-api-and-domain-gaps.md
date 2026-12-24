# 13 — API & Domain Gaps Analysis

Compares `docs/frontend-handoff/openapi.json` (**134 paths / 169 operations**) against Product Baseline v1.0. No backend files or official OpenAPI specs were modified.

| Area | Current Backend Contract | Product Baseline v1.0 Target | Gap Classification | Proposed Frontend Contract Strategy |
|---|---|---|---|---|
| **Org-wide inventory** | Project-scoped `/workspaces/{w}/projects/{p}/catalog/*` only | Authorized org-wide catalog independent of active project | **Contract Gap** | Preview implements org-wide selector; Connected stays project-scoped |
| **Workspaces vs Organizations & Teams** | `/workspaces`, `/projects`, members | Multi-team org (`Organization`, `Team`, capacity, handover) | **Domain Gap** | Preview models org + 6 teams; Connected uses `/workspaces` |
| **Roles vs Personas** | `workspace_admin`, `viewer`, `project_member`, platform admin | 17 personas (R01–R17) & 7 experience profiles (E01–E07) | **Domain Gap** | Preview maps personas -> scopes; Connected uses `/permissions` |
| **Customers & Demand** | Absent | `CustomerOrganization`, `CustomerContact`, `Request`, `Agreement`, `Commitment`, `ChangeRequest` | **Missing API** | Proposed contracts in `src/preview/domain/types.ts` (`@proposed`) |
| **Data Requirements & Coverage** | Absent | `Requirement`, `InformationElement`, `CoverageMapping`, `CoverageEvidence`, `DataGap` | **Missing API** | Proposed contracts; zero live requests sent |
| **Work Management** | Absent | `ProjectPhase`, `WorkPackage`, `Task`, `Dependency`, `Milestone`, `Risk`, `Blocker` | **Missing API** | Proposed contracts; independent 5-field project dimensions |
| **Asset vs Dataset vs File** | `/catalog/{kind}` exposes datasets/sources/publishers/assets/releases/snapshots/distributions/collectors | Unified `DataAsset` with 12 modalities, logical versions, and physical files | **Partial** | Map existing tabular assets seamlessly; non-tabular metadata preview-only |
| **Non-tabular Modalities** | Primarily CSV/tabular preview & profiling | 12 modalities (geospatial, audio, image, video, time-series, graph, stream, web, AI) | **Contract Gap** | Preview seeds all 12 modalities with specialized metadata |
| **Source Atlas** | `/catalog/sources` basic records; crawl submission `503`; URL acquisition `501` | Publisher, source assessment, stability, cost, schema drift, alternatives | **Partial / Gated** | Keep `501`/`503` gates honest in Connected & mock API |
| **Quality vs Acceptance** | `/quality/*` implements rules, sets, evaluations, eligibility, decisions | Link quality issues directly to remediation tasks, asset versions, and customer deliveries | **Partial** | Connect evaluations -> versions -> issues in Preview |
| **Product vs Delivery** | `/products`, versions, `/packages`, `/publications` (S3 gated) | Separate publication, delivery, receipt, feedback, rework, and customer acceptance | **Partial / Gated** | Preserve S3 gate; model deliveries/acceptances in Preview |
| **Internal vs External Visibility** | Internal API only; no customer portal endpoints | Strict external allowlist projection; separate customer threads & internal notes | **Missing API** | Preview implements explicit allowlist projections |
| **Collaboration** | Absent | Contextual threads, internal notes, mentions, decisions, minutes | **Missing API** | Proposed contracts in Preview |
| **Full Lineage Graph** | Partial provenance/evidence per dataset/asset | Cross-asset, column-level, source-drift impact traversal | **Contract Gap** (`DTR-102`) | Preview models DAG lineage edges for Scenario G |
| **Metadata Standards** | Open-ended JSON `metadata` | 7-section lifecycle-staged profile (DCAT/PROV-O/SKOS/DQV inspired) | **Partial** | Documented conceptually in `09-metadata-governance-profile.md` |

No invented live endpoints are called in Connected Mode. All simulation-only endpoints use `/api/v1/_preview/*` inside Vite `mock-api.ts` only.
