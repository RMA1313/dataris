# Frontend requirements

The web client uses React + TypeScript + Vite, Tailwind, and the existing shared UI direction. Keep API state in TanStack Query; use TanStack Table for dense catalog/operation grids when introduced. Support Persian RTL and English LTR, responsive layouts, keyboard operation, labelled controls, visible loading/empty/error states, and accessible status announcements. Client code formats and presents values; backend owns domain decisions.

| Area | Functional requirements | Current support |
|---|---|---|
| Workspace/project navigation | Sign-in, current user, workspace/project switcher, scoped permission-aware actions | Existing shell and workspace/project pages |
| Requirements | Requirement records, owners, status and traceability | No backend contract; future only |
| Discovery/acquisition | Catalog candidates, upload progress/session resume, acquisition history and gated action messaging | Upload supported; URL/crawl submit unavailable |
| Data catalog | Search, filters supported by API, pagination where returned, source/dataset/asset distinctions | Catalog APIs and pages exist; don't assume universal sorting |
| Dataset detail | Central engineering workspace: descriptive metadata, distributions/assets, preview/profile/schema, lineage/evidence, quality/acceptance, recipes, operations and products | APIs cover many panels; full lineage graph/requirements absent |
| Engineering Studio | Server-backed recipe edit, validate, preview, save revisions, pipeline plan/run and operation polling | Silver/Gold pages and APIs; broader pipeline UI incomplete |
| Quality/governance | Rules, evaluations, violations, comparisons, eligibility and explicit acceptance | APIs exist; dedicated UI incomplete |
| Data products | Product/version, package state, publication capability and evidence | APIs partial; managed publication gate must be prominent |
| Operations | Search/list/detail, known progress only, attempt history, server-offered cancel/retry/recovery | Operations UI exists; do not fabricate percent when `progress_known=false` |
| Knowledge/collaboration | Metadata/evidence and membership | No comments, requirement workflow, semantic mapping or knowledge graph API |
| Administration | Workspace/project memberships, scoped permissions, storage/admin controls | Partial; user directory and general role editor unavailable |

Never present local fixtures/design mocks as live records. If design-time examples are shown, label them as examples. Hide or disable gated actions based on capability response while preserving explanatory server status. UI route/role checks do not replace server authorization.
