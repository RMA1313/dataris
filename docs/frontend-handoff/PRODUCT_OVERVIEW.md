# Dataris product overview

## Purpose and users
Dataris is a project-scoped data acquisition, engineering, quality, and delivery workbench. Its users include data engineers, analysts, stewards, project managers, administrators, reviewers, and consumers. Personas describe tasks; persisted Dataris permissions determine access.

## Product boundary
The backend owns identity resolution, authorization, project isolation, validation, acquisition, processing, quality, acceptance, packaging, and publication decisions. The React/TypeScript web application is an API client. The current frontend uses Vite, Tailwind CSS, React Router, TanStack Query, i18next and a small shared UI layer. English and Persian locales are present; broader interface coverage and a dedicated engineering experience remain incomplete. No AI runtime is required or integrated.

## Modules
- Identity and access: OIDC sign-in, persisted local identity/session, scoped grants.
- Workspaces and projects: navigation, membership, project association and scope.
- Catalog: sources, datasets, assets, search, evidence, preview, profiling and identity links.
- Acquisition and storage: resumable upload, configured locations, policies, quotas, transfers and recovery.
- Engineering: Bronze operations, Silver transformations/recipes, Gold recipes, pipelines and execution history.
- Quality and governance: rules, rule sets, evaluations, comparisons, acceptance decisions and evidence.
- Products and operations: versioned products, package operations, publication requests, schedules, dispatch and recovery.

## Lifecycle
Register/associate a source and dataset in a project; acquire and preserve an asset; inspect discovery, schema and profile; execute Bronze/Silver/Gold or a pipeline; evaluate quality and record a separate acceptance decision; create a product/version; package and request authorized publication. Each step has its own records and gates. A successful operation does not itself establish quality, acceptance, or publication authorization.

See `DOMAIN_MODEL.md`, `CAPABILITY_MATRIX.md`, `WORKFLOWS.md` and `openapi.json` for implemented contracts. Roadmap proposals are not treated as capabilities.
