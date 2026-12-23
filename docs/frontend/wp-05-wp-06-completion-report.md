# WP-05 + WP-06 Completion Report (FE-019 through FE-035)

**Scope:** Frontend implementation of backend-supported Dataris product capabilities (`apps/web` and `docs/`). Backend Python code, OpenAPI contract, lockfiles, and dependencies were not modified. Accepted WP-02, WP-03, and WP-04 work was preserved intact. WP-07 was **not** started.

## Summary of Implemented Capabilities

| Area | Route | Key Capabilities Implemented | Honest Backend Gates & Constraints |
|---|---|---|---|
| **Quality & Acceptance** | `/workspaces/:workspaceId/projects/:projectId/quality` | Capabilities table, rules (list/create/archive with `ConfirmDialog`), rule sets (list/create/validate/archive with `ConfirmDialog`), evaluations (queue/list/inspect detail), acceptance eligibility check, explicit manual acceptance decisions (list/submit with `ConfirmDialog`). | Explicitly notes acceptance is never automatic (`automatic_decision: false`). |
| **Pipelines & Runs** | `/workspaces/:workspaceId/projects/:projectId/pipelines` | Capabilities display (node types & node/edge limits), pipeline definitions (list/create/validate/start run/archive with `ConfirmDialog`), runs (list/cancel/retry with `ConfirmDialog`). | Preview mode returns `501` for `POST .../pipelines/:id/runs` instead of simulating execution. |
| **Data Products, Versions, Packages & Publications** | `/workspaces/:workspaceId/projects/:projectId/products` | Capabilities banner (`bagit`, `frictionless-data-package-v2`, `local_archive`), products (list/create/archive with `ConfirmDialog`), versions panel (list/create), packages (submit/inspect), publications (history/submit). | Explicitly displays S3 publication disabled when `s3_publication: false` and shows worker/authorization readiness notice. Preview mode returns `501` for package/publication dispatch. |
| **Schedules** | `/workspaces/:workspaceId/projects/:projectId/schedules` | Wired existing tested `SchedulesPage` into lazy router, `AppShell` navigation, and `ProjectPage` quick links. | Uses existing contract and test baseline unchanged. |
| **Platform Administration** | `/admin` | Minimal platform role assignment (`POST /api/v1/admin/users/{user_id}/roles`) gated behind `ConfirmDialog`, with `encodeURIComponent` and server-side `instance:admin`/audit notice. | No fake user directory (backend exposes CLI bootstrap and role assignment by UUID only). Preview mode returns `501`. |

## Navigation, Design System & Bilingual Parity

- **`apps/web/src/shared/layout/AppShell.tsx`**: Removed `futureItems` placeholders. Promoted **Pipelines** and **Products** to real project-scoped routes, and added **Data quality**, **Schedules** (project-scoped), and **Administration** (`/admin`). When no project is active, project-scoped links remain clearly disabled with `Select workspace`.
- **`apps/web/src/features/projects/WorkspacePages.tsx`**: Added `ProjectPage` quick links for Quality, Pipelines, Products, and Schedules alongside Storage, Catalog, and Operations.
- **`apps/web/src/router.tsx`**: Lazy-loaded `QualityPage`, `PipelinesPage`, `ProductsPage`, `SchedulesPage`, and `AdminPage` with `RouteErrorBoundary`.
- **`apps/web/src/styles.css`**: Added responsive `.form-grid-two` layout (2 columns on desktop, 1 column at `<= 680px`) using existing tokens.
- **`apps/web/src/shared/i18n.ts`**: Added `common.saved`, promoted `navigation.*` keys, and full `quality.*`, `pipelines.*`, `products.*`, and `admin.*` namespaces with 100% EN/FA parity.
- **Accessibility fix**: Moved `<datalist id="quality-rule-set-options">` out of its parent `<label>` in `QualityPage.tsx` so screen readers announce `"Rule set"` cleanly without concatenating option text.

## API Coverage Summary

- **Quality (`/quality/*`)**: `GET /capabilities`, `GET/POST /rules`, `POST /rules/{id}/archive`, `GET/POST /rule-sets`, `POST /rule-sets/validate`, `POST /rule-sets/{id}/archive`, `GET/POST /evaluations`, `GET /evaluations/{id}`, `GET /acceptance-eligibility/{asset_id}/{evaluation_id}`, `GET/POST /acceptance-decisions`.
- **Pipelines (`/pipelines*`, `/pipeline-runs*`)**: `GET /pipelines/capabilities`, `GET/POST /pipelines`, `POST /pipelines/validate`, `POST /pipelines/{id}/archive`, `POST /pipelines/{id}/runs`, `GET /pipeline-runs`, `POST /pipeline-runs/{id}/cancel`, `POST /pipeline-runs/{id}/retry`.
- **Products (`/products*`, `/packages*`, `/publications*`)**: `GET /products/capabilities`, `GET/POST /products`, `DELETE /products/{id}`, `GET/POST /products/{id}/versions`, `POST /packages`, `GET /packages/{id}`, `GET/POST /publications`.
- **Administration**: `POST /api/v1/admin/users/{user_id}/roles` (CSRF-protected via `apiRequest`).

## Preview Fixture Isolation

- Added contract-aligned synthetic preview handlers in `apps/web/mock-api.ts` for Quality, Pipelines, Products, Versions, and Publications history.
- Async execution and privileged mutations (`POST .../pipelines/:id/runs`, `POST .../packages`, `POST .../publications`, `POST /admin/users/:id/roles`) honestly return `501` (`not_implemented`) in preview mode.

## Files Created & Modified

**Created:**
- `apps/web/src/features/quality/quality-api.ts`
- `apps/web/src/features/quality/QualityPage.tsx`
- `apps/web/src/features/quality/QualityPage.test.tsx`
- `apps/web/src/features/pipelines/pipelines-api.ts`
- `apps/web/src/features/pipelines/PipelinesPage.tsx`
- `apps/web/src/features/pipelines/PipelinesPage.test.tsx`
- `apps/web/src/features/products/products-api.ts`
- `apps/web/src/features/products/ProductsPage.tsx`
- `apps/web/src/features/products/ProductsPage.test.tsx`
- `apps/web/src/features/admin/AdminPage.tsx`
- `apps/web/src/features/admin/AdminPage.test.tsx`
- `docs/frontend/wp-05-wp-06-completion-report.md`

**Modified:**
- `apps/web/src/shared/i18n.ts`
- `apps/web/src/styles.css`
- `apps/web/src/router.tsx`
- `apps/web/src/shared/layout/AppShell.tsx`
- `apps/web/src/features/projects/WorkspacePages.tsx`
- `apps/web/mock-api.ts`
- `docs/frontend-handoff/README.md`

## Verification Results

All checks executed in `/app/applet` targeting `@dataris/web`:

- **Typecheck (`npm run typecheck --workspace=apps/web`)**: PASS (0 errors)
- **Lint (`npm run lint --workspace=apps/web`)**: PASS (0 errors, 0 warnings)
- **Unit tests (`npm run test --workspace=apps/web`)**: PASS — **17/17 files, 61/61 tests** (up from 13 files / 53 tests), including `i18n.test.ts` (EN/FA parity), `AppShell.test.tsx`, `QualityPage.test.tsx`, `PipelinesPage.test.tsx`, `ProductsPage.test.tsx`, and `AdminPage.test.tsx`.
- **Production build (`npm run build --workspace=apps/web`)**: PASS in `1.28s`
  - Main JS chunk: `index-FKSb0UfH.js` — `734.45 kB` / `221.89 kB` gzip (baseline `714.22 kB` / `216.74 kB` gzip)
  - CSS chunk: `index-DROrgCCi.css` — `46.30 kB` / `9.49 kB` gzip (baseline `46.16 kB` / `9.47 kB` gzip)
  - New lazy-loaded route chunks: `AdminPage` `2.58 kB`, `SchedulesPage` `8.02 kB`, `PipelinesPage` `13.81 kB`, `ProductsPage` `19.62 kB`, `QualityPage` `33.26 kB`
- **Production mock isolation (`apps/web/dist`)**: PASS — `0` hits for `mock-api`, `Synthetic Research`, `preview-csrf`, `preview@example.invalid`, or `X-Dataris-Preview`.
- **CSRF consolidation (`apps/web/src`)**: PASS — single production reader at `apps/web/src/shared/api/http.ts:24`.
- **Unsafe DOM / native dialog / dynamic exec audit**: PASS — `0` runtime hits.
- **Anti-slop & CSS token audit (`styles.css`)**: PASS — `79` defined tokens, `63` used, `0` missing; `0` pill radii (`999`), `0` thick left borders, `0` radial gradients (single pre-existing skeleton shimmer `linear-gradient` at line 734).

## Unverified Boundaries & Remaining Limitations

- **Live backend E2E**: **UNVERIFIED** — no live Dataris API server, PostgreSQL, Keycloak, or Airflow services are running in this container.
- **Real browser visual/responsive/RTL checks**: **UNVERIFIED** — no Chromium/Playwright binary is installed in this container.
- **Backend-gated capabilities**: Global user directory listing, S3 publication (`s3_publication: false`), URL acquisition (`501`), crawl submission (`503`), and requirements/comments/complete lineage graphs remain absent from the backend contract and were not fabricated in the UI.
- **Bundle chunk warning**: Vite continues to emit the pre-existing >500 kB warning on the main entry chunk (`734.45 kB`), which is unchanged in nature from WP-03/04.

**Status:** WP-05 + WP-06 (FE-019 through FE-035) complete within frontend scope. Stopped before WP-07.
