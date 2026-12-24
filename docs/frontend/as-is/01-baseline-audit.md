# FE-001 — Dataris Frontend Baseline and Product Design Audit

**Date:** 2026-12-23
**Scope:** Read-only baseline audit of `apps/web`, `apps/web/mock-api.ts`, and `docs/frontend-handoff/`
**Source code modified:** None (strictly audit-only)
**Evidence discipline:** Every claim below distinguishes **observed runtime/artifact facts**, **source-level findings**, and **unverified behavior**. No live browser screenshots were fabricated; headless browser binaries are unavailable in this container.

---

## 1. Executive Summary

Dataris already has a working **React 19 + TypeScript + Vite 8** single-page application in `apps/web/` backed by a substantial versioned backend contract (`docs/frontend-handoff/openapi.json`: **134 paths / 169 operations**, OpenAPI `0.1.0`). The core architecture preserves cookie-based OIDC sessions, `X-CSRF-Token` mutation headers, TanStack Query server-state caching, self-hosted `Vazirmatn-Variable.woff2`, CSS logical properties, and `prefers-reduced-motion`.

However, the frontend is currently at an **early engineering baseline with significant structural, visual, testing, localization, and operational-transparency gaps**:

- **Broken unit test baseline:** `npm run test` fails 1 of 14 tests (`CatalogPages.test.tsx > transformation editor > previews against the API and saves a project recipe`) with an unguarded `TypeError` in `TransformationPage.tsx:38`.
- **Broken styling token layer:** `apps/web/src/styles.css` references **7 undefined CSS custom properties** (`--background`, `--border`, `--foreground`, `--muted`, `--muted-foreground`, `--surface`, `--color-muted`), leaving catalog tables, engineering workspace, operations cards, transformation editor, and language switcher without defined colors/borders.
- **Unisolated preview mock risk:** `apps/web/mock-api.ts` activates automatically in Vite dev and preview whenever `DATARIS_API_ORIGIN` is unset, returning fake `healthy` status, fake signed-in user, fake `succeeded` Bronze operation, and fake preview rows **with zero UI indicator**. Production Docker builds (`apps/web/Dockerfile` + `nginx.conf`) do **not** include `mock-api.ts`.
- **Major OpenAPI surface unbuilt:** 39 of 134 API paths covering **Quality & Acceptance** (19 paths), **Pipelines** (13 paths), and **Data Products** (7 paths) have no frontend pages. `src/api/schema.ts` (generated OpenAPI types) has **zero imports** anywhere in `apps/web/src/`.
- **Localization drift:** While `i18n.ts` exists (32 KB), **318 inline `fa ? ... : ...` / `i18n.language.startsWith('fa')` expressions** are scattered across 10 feature files, bypassing translation catalogs and complicating review and RTL/LTR consistency.
- **Security & reliability findings:** Untrusted external crawl URLs rendered directly in `<a href={row.url}>` without protocol validation (`CrawlResultsPage.tsx:20`), native `window.confirm()` in `OperationsPage.tsx:121`, incomplete `sessionStorage` cleanup on upload cancel (`AcquisitionPage.tsx:107`), shared React state bug in `ProjectStoragePage.tsx:107,112`, and `SchedulesPage.tsx` orphaned (unrouted) with an unconfirmed delete wired to a `"Cancel"` button.
- **Performance baseline:** Single **570 KB raw (168.8 KB gzip)** JS bundle with zero route-level code splitting, plus **400 KB `icon.png`** and **447 KB `logo.png`** in `public/branding/`.

**Top immediate priorities (for subsequent approved tasks):**
1. Fix operational-transparency isolation of `mock-api.ts` (P0) and untrusted URL validation / unsafe destructive actions (P0/P1).
2. Establish a unified API client + typed OpenAPI contract consumption (`src/api/schema.ts`) and fix the failing `TransformationPage` test/guard (P1).
3. Define a complete light/dark semantic design token system (eliminating the 7 undefined CSS variables and tiny 8–10 px typography) and migrate inline translations into structured i18n catalogs (P1).
4. Decompose monolithic feature files (`CatalogPages.tsx` 53 KB, `TransformationPage.tsx` 21 KB, `AcquisitionPage.tsx` 20 KB) and introduce route-level code splitting and shared UI primitives (P2).

---

## 2. Current Frontend Architecture

### 2.1 Technology Stack & Dependency Versions

Measured from `package.json` (root workspace wrapper) and `apps/web/package.json`:

| Layer | Package / Tool | Declared Version | Notes |
|---|---|---|---|
| Runtime | Node.js (container) | `v22.24.0` (`>=22.13.0` engine) | npm `10.9.9`, workspace at root `package.json` |
| UI Framework | `react` / `react-dom` | `^19.0.0` | StrictMode enabled in `main.tsx` |
| Routing | `react-router-dom` | `^7.1.1` | `createBrowserRouter` in `src/router.tsx` |
| Server State | `@tanstack/react-query` | `^5.62.8` | Default `retry: 2`, `refetchOnWindowFocus: true` |
| i18n | `i18next` / `react-i18next` | `^27.2.16` / `^18.0.4` | Default language `fa` (`src/shared/i18n.ts:39`) |
| Icons | `lucide-react` | `^0.468.0` | Used in `AppShell`, `StatusPage`, `IdentityPages` only |
| Styling | `tailwindcss` / `postcss` / `autoprefixer` | `^3.4.17` / `^8.4.49` / `^10.4.20` | Tailwind directives present, **almost zero Tailwind utility classes used**; 333-line hand-written CSS in `styles.css` |
| Build & Test | `vite` / `vitest` / `typescript` | `^8.4.2` / `^5.1.2` / `~5.7.2` | `tsc -b` strict mode (`tsconfig.app.json`, `tsconfig.node.json`) |
| Contract Tooling | `openapi-typescript` | `7.10.1` | Generated `src/api/schema.ts`, **currently unused** |
| E2E Tooling | `@playwright/test` | `1.66.0` | Used by `apps/web/scripts/verify-*.mjs`; browser binaries **not installed** in this container |
| Lint | `eslint` / `typescript-eslint` | `^10.17.0` / `^8.75.0` | Passes with code 0 |

### 2.2 Application Structure & Entry Points

- `apps/web/index.html` — static HTML shell, default `<html lang="en" dir="ltr" data-type="software" data-radius="sharp">`, overridden at runtime by `i18n.ts:46`.
- `apps/web/src/main.tsx` (25 lines) — instantiates `QueryClient`, imports `shared/i18n`, `styles.css`, mounts `RouterProvider`.
- `apps/web/src/router.tsx` (41 lines) — defines all routes eagerly (no `React.lazy` / route splitting).
- `apps/web/src/shared/` — `AppShell.tsx` (9.2 KB), `i18n.ts` (32 KB), `api/status.ts`, `api/useSystemStatus.ts`, `ui/Button.tsx`, `ui/Card.tsx`, `ui/cn.ts`.
- `apps/web/src/features/` — feature folders:
  - `identity/` (`IdentityProvider.tsx`, `ProtectedApplication.tsx`, `IdentityPages.tsx`, `identity-context.ts`)
  - `status/` (`StatusPage.tsx`, `StatusPage.test.tsx`)
  - `projects/` (`WorkspacePages.tsx` 16 KB, `ProjectStoragePage.tsx` 17 KB)
  - `catalog/` (`CatalogPages.tsx` **53 KB**, `AcquisitionPage.tsx` **20 KB**, `SchedulesPage.tsx` 5.8 KB unrouted, `CatalogPages.test.tsx`)
  - `operations/` (`OperationsPage.tsx` 14 KB, `operations-api.ts`, `CrawlResultsPage.tsx` 6.3 KB, `OperationsPage.test.tsx`)
  - `transformations/` (`TransformationPage.tsx` **21 KB**, `transformations-api.ts`)
  - `gold/` (`GoldStudioPage.tsx` 9.1 KB)
- `apps/web/src/api/schema.ts` — generated OpenAPI types (**0 imports in `src/`**).
- `apps/web/mock-api.ts` (554 lines) — preview stub mounted by `apps/web/vite.config.ts` when `DATARIS_API_ORIGIN` is unset.

### 2.3 Key Architectural Debt

1. **No shared HTTP/API client:** `csrf()` cookie parsing and `fetch('/api/v1...')` wrappers are duplicated across **9 separate files** (`IdentityProvider.tsx`, `WorkspacePages.tsx`, `ProjectStoragePage.tsx`, `CatalogPages.tsx`, `AcquisitionPage.tsx`, `SchedulesPage.tsx`, `operations-api.ts`, `transformations-api.ts`, `GoldStudioPage.tsx`).
2. **Inconsistent error envelope parsing:** `API_INTEGRATION.md` documents `{ error: { code, message } }`, whereas `AcquisitionPage.tsx:79,95,123,125` reads `result.detail` (FastAPI default shape) and several handlers swallow response bodies completely.
3. **Minified/single-line source formatting:** `CatalogPages.tsx` (53 KB in 213 lines), `TransformationPage.tsx` (21 KB in 41 lines), `GoldStudioPage.tsx` (9.1 KB in 23 lines), `CrawlResultsPage.tsx` (6.3 KB in 25 lines), `WorkspacePages.tsx` (16 KB in 76 lines), and `i18n.ts` (32 KB in 50 lines) pack huge JSX/logic trees onto single lines, hurting maintainability and diff review.
4. **Unused `schema.ts` & Tailwind setup:** Both `src/api/schema.ts` and `tailwind.config.js` are configured but bypassed in practice.
5. **No ErrorBoundary:** Neither `main.tsx` nor `router.tsx` configures a React `errorElement` or ErrorBoundary. Uncaught runtime errors (like the current `TransformationPage.tsx:38` crash) unmount the view.
6. **Stale root/Docker mismatch:** `apps/web/Dockerfile` copies `package.json package-lock.json ./` inside `apps/web`, whereas no `apps/web/package-lock.json` exists in this imported workspace (`package.json` workspace lives at repo root). Note: this reflects the GitHub import state and should be confirmed against the canonical CI/CD build.
7. **Orphaned scripts/files:** `apps/web/.cache-r04b3-upload.mjs` and `apps/web/apps/web/r04b3-upload-acceptance.mjs` (nested duplicate `apps/web/apps/web/` path) sit inside `apps/web/`.
8. **Vite 8 config warning:** `apps/web/vite.config.ts:3` imports `./mock-api` without `.ts` extension, triggering Vite's native config loader deprecation warning during `vitest run`.

---

## 3. Complete Page & Route Inventory

Classification uses the required taxonomy. Because no live Python/PostgreSQL/Keycloak backend runs in this container, pages backed by real `fetch('/api/v1/...')` calls are classified as **Implemented but not verified** (or **Preview or mock implementation** when observed via `mock-api.ts`) rather than **Operational with real backend integration**.

| Route | Component | Purpose | Main Backend Endpoints | Status | Responsive / i18n Notes | Known Problems |
|---|---|---|---|---|---|---|
| `/sign-in` | `IdentityPages.tsx` (`SignInPage`) | OIDC sign-in entry | `GET /api/v1/auth/login` | Implemented but not verified | Fluid centered card; i18n keys | No language switcher on sign-in page (`IdentityPages.tsx:12-20`) |
| `/auth/callback` | `IdentityPages.tsx` (`AuthCallbackPage`) | Post-OIDC redirect handler | Redirect only | Implemented but not verified | Minimal centered card; i18n keys | No retry/back link on `failed` state |
| `/access-denied` | `IdentityPages.tsx` (`AccessDeniedPage`) | Permission denied view | None | Implemented but not verified | i18n keys | No navigation link back to `/overview` or `/workspaces` |
| `/_identity/probe` | `IdentityPages.tsx` (`AuthorizationPage`) | Authz verification probe | `GET /api/v1/auth/protected` | Implemented but not verified | i18n keys | Internal probe route exposed in router |
| `/` | `Navigate` | Redirects to `/overview` | — | Implemented | — | — |
| `/overview` | `StatusPage.tsx` | Instance health & capabilities | `GET /api/v1/status` | Preview or mock implementation (live backend unverified) | 3-col → 1-col @680px; i18n keys | Classic 3 KPI cards + 2 lower cards layout; tiny 9–10 px text |
| `/workspaces` | `WorkspacePages.tsx` (`WorkspacePage`) | List/create workspaces | `GET/POST /workspaces` | Preview or mock implementation | Stacked form + list; i18n keys | No empty state; no validation feedback beyond native `required`; raw errors |
| `/workspaces/:workspaceId` | `WorkspacePages.tsx` (`WorkspacePage`) | Workspace projects, associate, members | `/workspaces/:id`, `/projects`, `/permissions`, `/members`, `/registry-project-candidates` | Preview or mock implementation | Stacked sections; i18n keys | Form submits create project immediately; associate sends hardcoded `name: 'Existing project'` (`line 47`); `window.location.assign` avoided here but no confirmation on member remove |
| `/workspaces/:workspaceId/projects/:projectId` | `WorkspacePages.tsx` (`ProjectPage`) | Project detail, settings, archive, members | `/projects/:id`, `/archive`, `/members`, `/permissions` | Preview or mock implementation | Full-width stacked cards; mixed i18n + inline `fa ?` | Oversized full-width buttons; raw UUID sans-serif; unconfirmed **Archive project** with `window.location.assign` (`line 71`); no confirmation on member remove |
| `.../catalog` & `.../catalog/:kind` | `CatalogPages.tsx` (`CatalogPage`) | Registry browse/search/register (8 kinds) | `/catalog/{kind}`, `/catalog/capabilities` | Preview or mock implementation | Horizontal scroll table; `@640px` fixed table layout crushes columns; heavy inline `fa ?` | Undefined CSS vars (`--border`, `--surface`, `--muted-foreground`); default `sort=name` applied to all kinds (even snapshots/assets); no debounce; no column sorting controls |
| `.../catalog/datasets/:datasetId` | `CatalogPages.tsx` (`DatasetPage` / `DatasetWorkspace`) | Dataset detail tabs (overview/metadata/files/versions/evidence) | `/catalog/datasets/:id`, `.../evidence` | Partially implemented | Basic tabs; inline `fa ?` | **Missing CSS rules** for `.dataset-tabs`, `.dataset-summary`, `.capability-note` (not defined in `styles.css`!); raw JSON `<pre>` evidence dumps; missing quality/acceptance/lineage/recipes/products integration |
| `.../catalog/:kind/:entityId` | `CatalogPages.tsx` (`EntityPage`) | Generic entity + asset engineering workspace + bronze + preview + storage transfers | `/catalog/:kind/:id`, `/profile`, `/preview`, `/operations/bronze`, `/storage/transfers`, `/identity/*`, `/associations/*` | Partially implemented | Stacked panels; inline `fa ?` | **53 KB monolith**; mixes raw JSON `<pre>` dumps with forms; embeds entire `TransformationPage` inline inside a tab; unconfirmed deactivate association (`line 185`); no confirmation on transfer/relocate |
| `.../acquisitions` | `AcquisitionPage.tsx` | Resumable file upload + URL/API/Crawl forms | `/acquisitions/upload-sessions`, `/operations/url`, `/operations/api`, `/operations/crawls` | Partially implemented / Gated | Single-column forms; mixed i18n + inline `fa ?` | URL acquisition calls `/operations/url` (not clearly marked gated); crawl form is still editable/submittable even though backend returns 503; `cancel()` forgets to remove `upload-sha256:${projectId}`; custom hand-rolled SHA-256; shares `dataset`/`source` state across all 3 forms |
| `.../transformations` | `TransformationPage.tsx` | Silver/semantic/reference-alignment recipe studio | `/transformations/*`, `/transformation-recipes`, `/operations/silver` | Partially implemented (**failing test**) | Stacked cards; 61 inline `fa ?` | **Crashes on `silverOperations.data?.items.filter(...)` (`line 38`)**; Silver run button permanently disabled with hardcoded message rather than capability API; unconfirmed recipe archive; raw JSON `<pre>` preview instead of table |
| `.../gold-studio` | `GoldStudioPage.tsx` | Gold join/union recipe studio & bounded preview | `/gold/inputs`, `/gold/recipes`, `/gold/preview` | Partially implemented | Stacked sections; inline `fa ?` | No edit/delete/revision switcher; no validation endpoint call (`/gold/validate`); no Silver/Gold run execution UI; preview metrics shown via raw `JSON.stringify` (`line 20`) |
| `.../storage` | `ProjectStoragePage.tsx` | Project permitted roots, policies, quota, recovery, workspace root registration | `/storage`, `/storage/quota`, `/storage/:id/validate`, `/storage/recovery`, `/storage/registered` | Partially implemented | Unstyled `<ul>` lists + forms; 48 inline `fa ?` | **Bug:** Two different `<select>` elements share `storageId` state (`lines 107 & 112`); unconfirmed destructive recovery/reconcile actions; raw JSON recovery reports; `toLocaleString()` omits `i18n.language` |
| `.../operations` | `OperationsPage.tsx` | Project operation list + asset UUID filter | `GET /operations` | Preview or mock implementation | Filter bar wraps @720px; mixed i18n + inline `fa ?` | Polling every 3s when active; card-list instead of scannable table; no operation type/status filter |
| `.../operations/:operationId` | `OperationsPage.tsx` (`OperationDetailPage`) | Lifecycle, progress, checkpoint, attempt history, cancel/retry/recover | `GET /operations/:id`, `POST .../cancel|retry|recover` | Preview or mock implementation | 2-col → 1-col @720px; mixed i18n + inline `fa ?` | Uses **native `window.confirm()`** (`line 121`); raw JSON `<pre>` for progress and failure details |
| `.../crawls` | `CrawlResultsPage.tsx` | Crawl candidates list, selection, handoff | `/crawls/candidates`, `.../select`, `.../acquire-url` | Blocked by backend dependencies (crawl 503) | Scrollable table; 26 inline `fa ?` | **Security:** Unvalidated `<a href={row.url}>` (`line 20`); polls every 5s unconditionally even when idle; not linked from `AppShell` navigation |
| *(unrouted)* | `SchedulesPage.tsx` | Acquisition schedules CRUD + history | `/schedules`, `/schedules/:id/history` | Partially implemented (unrouted) | No `page-stack` class; raw `<article>` markup | **Not registered in `router.tsx`**; uses `t('common.cancel')` button to **DELETE** a schedule immediately with no confirmation (`line 33, 36`); `JSON.parse` without inline validation |
| *(missing)* | — | **Pipelines** (13 OpenAPI paths) | `/pipelines/*`, `/pipeline-runs/*` | Missing | — | Disabled "Soon" item in `AppShell.tsx:13` |
| *(missing)* | — | **Quality & Acceptance** (19 OpenAPI paths) | `/quality/*` | Missing | — | No nav item or route |
| *(missing)* | — | **Data Products / Packaging / Publication** (7 OpenAPI paths) | `/products/*`, `/packages/*`, `/publications/*` | Missing | — | Disabled "Soon" item in `AppShell.tsx:14` |
| *(missing)* | — | **Platform Administration & Settings** (`/admin/users/{id}/roles`) | `/admin/users/{id}/roles` | Missing | — | Disabled "Soon" item in `AppShell.tsx:72` |
| *(missing)* | — | **Requirements / Comments / Full Lineage Graph** | No OpenAPI contract | Blocked by backend dependencies | — | Documented as absent in `AI_STUDIO_CONTEXT.md` |

---

## 4. Existing Component Inventory

| Component / Helper | Path | Usage | Recommendation | Notes |
|---|---|---|---|---|
| `Button` | `src/shared/ui/Button.tsx` | Used in `StatusPage`, `OperationsPage` | **IMPROVE** | Only 4 variants (`default`, `secondary`, `ghost`, `link`); lacks `destructive`, `loading` state, proper `type="button"` default; **most pages bypass it** using raw `<button className="ui-button ...">` |
| `Card`, `CardHeader`, `CardContent` | `src/shared/ui/Card.tsx` | Used in `StatusPage`, `OperationsPage` | **CONSOLIDATE** | `CardHeader` / `CardContent` have **no CSS rules** in `styles.css` and are unused; overuse of bordered cards across views |
| `cn` | `src/shared/ui/cn.ts` | Used in `Button`, `Card` | **PRESERVE** | Tiny, clean utility |
| `AppShell` | `src/shared/layout/AppShell.tsx` | Protected layout shell | **REDESIGN** | Good structural shell + RTL sidebar logic; workspace switcher truncates badly (`Work...` in artifact); missing links for Transformations, Schedules, Crawls, Storage, Quality, Products, Pipelines; no command palette; footer hardcodes `Local instance` |
| `IdentityProvider` | `src/features/identity/IdentityProvider.tsx` | Auth gate | **PRESERVE / IMPROVE** | Sound cookie/OIDC pattern; `window.location.pathname` omits query string on redirect (`line 35`) |
| `useSystemStatus` / `status.ts` | `src/shared/api/` | Status polling | **PRESERVE** | Clean abortable fetch; consider pausing when tab hidden |
| `StatusPage` | `src/features/status/StatusPage.tsx` | `/overview` | **REDESIGN** | Generic 3-KPI-card + 2-panel template; needs real orientation value once workspaces/projects/operations summaries exist |
| `CatalogPage`, `DatasetPage`, `EntityPage` | `src/features/catalog/CatalogPages.tsx` | Catalog & dataset/asset workspace | **REDESIGN & SPLIT** | Split 53 KB monolith into focused modules (`CatalogListPage`, `DatasetDetailPage`, `AssetDetailPage`, `MetadataEditor`, `IdentityResolver`, `StorageTransfersPanel`, `EvidencePanel`); add real data tables |
| `AcquisitionPage` | `src/features/catalog/AcquisitionPage.tsx` | Upload / URL / API / Crawl | **REDESIGN & SPLIT** | Separate method tabs/disclosure; clearly gate URL (501) and Crawl (503) based on backend capabilities; isolate state per method; fix `upload-sha256` cleanup |
| `TransformationPage` | `src/features/transformations/TransformationPage.tsx` | Silver Studio | **IMPROVE / SPLIT** | Fix crash at line 38; replace raw JSON preview with structured diff table; add capability-gated execution |
| `GoldStudioPage` | `src/features/gold/GoldStudioPage.tsx` | Gold Studio | **IMPROVE** | Connect `/gold/validate`, recipe edit/delete/revisions, structured metrics display |
| `OperationsPage` / `OperationDetailPage` | `src/features/operations/OperationsPage.tsx` | Operations list & detail | **IMPROVE** | Replace card list with compact table; replace `window.confirm()` with accessible in-app dialog |
| `ProjectStoragePage` | `src/features/projects/ProjectStoragePage.tsx` | Storage & quotas | **IMPROVE** | Fix shared `storageId` state bug; add clear quota usage bars + confirmation dialogs for destructive recovery |
| `WorkspacePage` / `ProjectPage` | `src/features/projects/WorkspacePages.tsx` | Workspaces & projects | **IMPROVE** | Fix oversized full-width buttons; add confirmation modal for archive & member removal; replace `window.location.assign` with `navigate` |
| `SchedulesPage` | `src/features/catalog/SchedulesPage.tsx` | Schedules | **IMPROVE** | Either wire into router behind capability check or remove; fix delete label (`Cancel` → `Delete` + confirm) |
| `CrawlResultsPage` | `src/features/operations/CrawlResultsPage.tsx` | Crawl candidates | **IMPROVE** | Validate external URL protocol; pause/remove unconditional 5s polling; add clear gated status notice |
| Missing shared primitives | — | — | **ADD (in future tasks)** | Unified API client, `DataTable`, `Dialog`/`ConfirmDialog`, `Toast`, `Badge`/`StatusIndicator`, `Tabs`, `Select`, `Input`, `EmptyState`, `Skeleton`, `CopyButton`, `ErrorBoundary`, `PageHeader` |

---

## 5. API Integration & Mock Environment Assessment

### 5.1 OpenAPI Coverage Gap

From `docs/frontend-handoff/openapi.json` (`info.version: 0.1.0`, **134 paths / 169 operations**):

| Path Family | OpenAPI Paths | Frontend Coverage |
|---|---|---|
| `identity/admin` | 12 | Auth flows covered; `/admin/users/{id}/roles` **missing** |
| `/health`, `/ready`, `/status` | 3 | `/status` only |
| `workspaces/projects` | 10 | Covered (baseline CRUD/members/associate/archive) |
| `acquisitions` | 7 | Resumable upload sessions covered; direct `/upload` unused; `/url` (501) gated |
| `catalog` | 14 | Mostly covered (missing dedicated global `/catalog/search` UI) |
| `crawls` | 4 | Candidate page exists (unlinked); `/operations/crawls` (503) gated |
| `gold` | 10 | Partial (`inputs`, `recipes` list/create, `preview` only; missing `validate`, `revisions`, `capabilities`, `operations/gold`) |
| `operations` | 12 | List/detail/cancel/retry/recover/bronze/url/api covered; `reconcile`, `silver`, `gold` missing |
| `products` | 7 | **0% covered** |
| `pipelines` | 13 | **0% covered** |
| `quality` | 19 | **0% covered** |
| `schedules` | 3 | Written in `SchedulesPage.tsx` but **unrouted** |
| `storage` | 12 | Mostly covered (missing transfer details/cancel views) |
| `transformations` | 8 | Partial (missing validation endpoint & capability check; run disabled) |

### 5.2 Critical `mock-api.ts` & Isolation Assessment

- **Activation condition (`apps/web/vite.config.ts:8,11`):** `mockApiPlugin()` mounts on **both** `configureServer` (`npm run dev`) and `configurePreviewServer` (`npm run preview`) whenever `process.env.DATARIS_API_ORIGIN` is unset.
- **Production build check (`apps/web/Dockerfile` + `nginx.conf`):** `vite build` produces static assets in `apps/web/dist/` that nginx serves while proxying `/api/` to `http://api:8000`. **`mock-api.ts` is NOT bundled into `dist/`** — verified by checking imports (`mock-api.ts` is imported only inside `vite.config.ts`).
- **Operational-transparency violation (P0):** When running under Vite dev/preview without `DATARIS_API_ORIGIN`, `mock-api.ts` silently returns:
  - `GET /api/v1/status` → `application.status: "available"`, `database.status: "ready"`, `identity_provider: "configured"`, `version: "0.1.0-preview"` (looks indistinguishable from a real healthy server).
  - `GET /api/v1/auth/me` → auto-authenticates as `Dataris Engineer (engineer@dataris.local)`.
  - `GET /api/v1/workspaces/.../operations` → fabricated `succeeded` Bronze operation (`exec-mock-1`, `rows_processed: 120`).
  - `GET .../catalog/assets/:id/preview` → fabricated CSV rows (`2024, 1, 1.24`).
  - `POST /api/v1/workspaces`, `projects`, `catalog/*`, `gold/recipes`, `transformation-recipes` → mutates in-memory arrays and returns `201 Created`.
  - Unknown `GET /api/*` → silently returns `200 { items: [] }`; unknown non-GET → `501`.
- **Shape mismatches vs real backend:**
  - `mock-api.ts` returns `{ columns, rows }` for asset preview (`line 395`), **missing `state: 'available'`**, which `CatalogPages.tsx:191` requires (`preview.data?.state === 'available'`) — so asset preview **never renders** in mock mode!
  - `mock-api.ts` returns `{ status: 'connected' }` instead of OpenAPI-typed models for many endpoints; `GET .../catalog/datasets/:id/evidence` returns `{ schema: { status: 'verified' }, quality: { status: 'passed' } }` without `state`/`items` expected by `Evidence` (`CatalogPages.tsx:158`).
  - `mock-api.ts` returns `{ permissions: ALL_PERMISSIONS }` omitting any real permission error simulation.
- **Recommended isolation strategy (do not implement in FE-001):**
  1. Require explicit opt-in env flag (`VITE_DATARIS_MOCK_MODE=true` / `DATARIS_MOCK_API=1`) rather than silently activating whenever `DATARIS_API_ORIGIN` is unset.
  2. When mock mode is active, expose an unmistakable persistent non-dismissible banner in `AppShell` (`Preview / Simulated Data — Not Connected to Dataris Backend`) and return clearly labeled synthetic identifiers.
  3. Match exact OpenAPI schemas (e.g., `state: 'available'`, `{ error: { code, message } }` envelopes) and fail visibly on gated routes (501 for `/acquisitions/url`, 503 for `/operations/crawls`).

---

## 6. Visual & Product Design Assessment

**Observation basis:** Inspected real artifact screenshots (`apps/web/artifacts/status-overview-desktop.png`, `status-overview-recovered.png`, `m14c/workspace-project-owner.png`) plus full source review of `styles.css` and all page TSX files. *(Note: `status-overview-desktop.png` predates the current `AppShell.tsx` nav items—it displays `Catalog/Sources/Pipelines/Products Soon`, whereas current code displays `Overview/Workspaces/Data catalog/Operations/Gold Studio/Pipelines/Products`.)*

### 6.1 Concrete Visual & Anti-Pattern Findings

1. **Undefined CSS variable cascade (P1):** `styles.css` lines 8–73 reference `--border`, `--surface`, `--foreground`, `--muted`, `--muted-foreground`, `--background`, and `--color-muted` which are **never defined** in `:root` (lines 75–98). Only `--color-ink`, `--color-canvas`, `--color-surface`, `--color-accent`, `--font-sans`, `--font-size-*`, `--space-*`, `--radius-*`, `--sidebar-width` are defined. Result: catalog tables, engineering tabs/metrics, transformation editor, operations cards, and language switcher render without reliable colors, borders, or dark-mode adaptation.
2. **Repetitive card-driven Overview (`StatusPage.tsx`, `status-overview-desktop.png`):** Three identical KPI cards (`Application`, `Engineering engine`, `Database readiness`) sit above two boxed lower panels (`Application capabilities`, `ACCESS BOUNDARY`). Excessive white space inside cards (`min-height: 162px` / `181px`) paired with tiny 9–10 px labels resembles an admin template rather than a Linear/Vercel-caliber engineering workbench.
3. **Oversized full-width buttons & card-wrapped forms (`workspace-project-owner.png`, `WorkspacePages.tsx:74`):** Both `Save changes` and `Archive project` stretch across the full ~900 px container width inside a giant bordered `.project-form` card. `Archive project` (destructive) sits directly below `Save changes` with secondary styling and no visual separation.
4. **Sidebar workspace switcher crowding (`workspace-project-owner.png`, `AppShell.tsx:54`):** Inside a 248 px sidebar, `.workspace-switcher` renders avatar `D` + `Workspace / Current context` + a native `<select>` simultaneously, truncating **"Workspace"** to **"Work..."**!
5. **Tiny unreadable typography (`styles.css`):** **30 CSS rules** use `font-size: 8px`, `9px`, or `10px`, and base `body` is `12px` (`--font-size-body: 12px`). Buttons are `10px`–`11px`, footer on mobile is `8px`! This falls far below comfortable reading for multi-hour desktop engineering work (especially Persian Vazirmatn, which requires slightly larger optical sizing than Latin Inter).
6. **Raw JSON dumps instead of designed technical surfaces:** `CatalogPages.tsx:119,126,127,158,211`, `OperationsPage.tsx:138,143`, `TransformationPage.tsx:35,36`, `ProjectStoragePage.tsx:125`, and `CrawlResultsPage.tsx:21` dump `JSON.stringify(..., null, 2)` directly in `<pre>` blocks for evidence, provenance, preview comparisons, failure diagnostics, and recovery reports.
7. **Incomplete dark theme (`styles.css:100-105, 215-286`):** Only a handful of selectors override colors under `:root[data-theme="dark"]`. `.project-form`, `.member-panel`, `.project-row`, `.ui-button-secondary`, `.ui-card`, `.notice`, `.empty-panel`, `.language-switcher`, and `.identity-card` remain light-mode hardcoded or break contrast in dark theme.
8. **Missing styles for shipped markup:** `.dataset-tabs`, `.dataset-summary`, `.capability-note`, `.project-actions`, `.catalog-page`, `.page-header`, `.catalog-record`, `.ui-card-header`, `.ui-card-content`, and `.operation-checkpoint` are used in TSX but have **zero CSS definitions** in `styles.css`.
9. **Mixed corner radii & elevation:** `--radius-control: 3px` and `--radius-panel: 5px` coexist with hardcoded `.65rem` (10.4 px), `.8rem` (12.8 px), `.55rem`, `.5rem`, `8px`, `999px` pills, and `backdrop-filter: blur(14px)` on `.topbar`.
10. **Raw UUID & status presentation:** `workspace-project-owner.png` shows `active` as raw lowercase text above the heading and UUIDs in proportional sans-serif instead of `font-mono` with copy-to-clipboard feedback.
11. **What works and should be PRESERVED:** Clean dark slate sidebar (`#101c2d`) + calm emerald accent (`#0c9b72` / `#137d61`) establishes a restrained, trustworthy visual direction; crisp local Vazirmatn font; breadcrumb orientation bar; clean topbar density without cluttered banners.

---

## 7. Interaction & Motion Audit

- **Defined states:** Buttons have `:hover` and `:disabled`; `button:focus-visible` and `a:focus-visible` have a visible `2px solid #18b889` outline (`styles.css:110`).
- **Missing focus indicators:** `input`, `select`, `textarea`, and `summary` are **not** included in the `:focus-visible` rule (`styles.css:110`).
- **Missing dialogs/drawers:** Zero accessible modal/drawer components. Destructive actions either use native `window.confirm()` (`OperationsPage.tsx:121` — blocks thread, disallowed in sandboxed iframes) or execute immediately with **no confirmation** (archive project, remove workspace/project member, delete schedule, archive recipe, deactivate association, storage recovery reconciliation).
- **Popover accessibility:** Profile menu (`AppShell.tsx:87-92`) has no Escape-key close, no outside-click dismissal, no arrow-key focus management, and no focus restoration.
- **No copy-to-clipboard micro-interaction** for UUIDs, SHA-256 hashes, operation IDs, or execution IDs.
- **No toast / inline undo / transient confirmation feedback:** Status messages render as raw `<p role="status">` lines jumping layout height.
- **Motion tokens:** No shared duration/easing tokens in `:root`. Only ad-hoc `.14s ease`, `.18s ease`, `.2s ease`, and a spinner keyframe exist. `prefers-reduced-motion: reduce` **is** properly handled (`styles.css:330-332`).
- **No command palette or keyboard shortcuts** (`Cmd+K`, `/` search focus, Esc to close panels).
- **Polling behavior:** `useSystemStatus` polls every 15s continuously; `CrawlResultsPage.tsx:14` polls every **5s unconditionally** even with zero active crawls.

---

## 8. Responsive Design Audit

**Verification limitation:** Live browser binaries (`chromium` / Playwright cache) are **not installed** in this container (`NO_SYSTEM_CHROME`, empty `~/.cache/ms-playwright/b`). Therefore, viewport widths **320, 390, 768, 1024, 1440, and 1920 px** were **audited at source level** against `styles.css` media queries (not captured via live browser in this run):

- **Breakpoints in `styles.css`:** `@media (max-width: 920px)`, `@media (max-width: 720px)`, `@media (max-width: 680px)`, `@media (max-width: 640px)`.
- **Observed artifact widths:** Desktop screenshots exist only in `apps/web/artifacts/` (pre-audit captures).
- **320px / 390px (source-level risks):**
  - Sidebar collapses to off-canvas drawer correctly under `680px` with RTL flip (`[dir="rtl"] .sidebar { transform: translateX(100%) }`).
  - `.catalog-table` switches to `table-layout: fixed` with `overflow-wrap: anywhere` at `640px` (`styles.css:73`), which forces multi-column catalog tables (4–7 columns) into unreadable narrow vertical character stacks instead of horizontal scrolling or adaptive rows!
  - `.engineering-table` has `min-width: 760px` (`styles.css:26`), which overrides cleanly only inside scroll wrapper—**but** `.catalog-table` at `640px` resets `min-width: 0`.
  - `.topbar-actions` hides context/connection label/profile name at `680px`, leaving menu + language `<select>` + theme button + avatar in `56px` height — tight at `320px`.
  - Touch targets: `.ui-button-sm` is `31px` height, `.ui-button-icon` is `34px`, `.theme-button` / `.profile-trigger` / table links are smaller than the recommended **44×44px** mobile target.
- **768px / 1024px (source-level):** Fixed `248px` sidebar leaves ~520px content width at `768px` (drawer breakpoint is `680px`, not `768px`/`1024px`, causing cramped 2-column `.operation-detail-grid` and `.status-grid` at tablet portrait `768px`!).
- **1440px / 1920px (source-level):** `.main-content` caps at `width: min(1180px, 100%)` centered, and `.operation-page` caps at `max-width: 1120px` — acceptable for prose/forms, slightly narrow for dense data exploration / multi-column catalog & schema tables on ultrawide monitors.

---

## 9. Security Audit (Source-Level)

No destructive security testing was performed. No secret values exist in `apps/web/`.

| Check | Status | Evidence & Assessment |
|---|---|---|
| XSS / Unsafe HTML | **Clean (confirmed)** | Zero uses of `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `document.write`, `eval`, or `new Function` in `apps/web/src/`. |
| Untrusted URL `href` | **Confirmed vulnerability (P1)** | `CrawlResultsPage.tsx:20` renders `<a href={row.url} target="_blank" rel="noreferrer">{row.url}</a>` directly from backend crawl data without enforcing `http:`/`https:` protocol allowlist (`javascript:` / `data:` risk if backend ever emits unexpected scheme). Also prefer `rel="noopener noreferrer"`. |
| Session & token storage | **Clean (confirmed)** | Zero auth tokens stored in `localStorage` or `sessionStorage`. Only UI preferences (`dataris-theme`, `dataris-language`) in `localStorage` and resumable upload metadata (`upload:*`, `upload-name:*`, `upload-sha256:*`) in `sessionStorage`. |
| CSRF protection | **Preserved with duplication risk (P2)** | State-changing calls send `X-CSRF-Token` from `dataris_csrf` cookie across 9 duplicated helpers. Centralizing avoids accidental omission on future routes. Note `CatalogPages.tsx:21` sends `X-CSRF-Token` even on `GET` requests (unnecessary header exposure). |
| Open redirect guard | **Good (with minor gap)** | `IdentityPages.tsx:11,30` validates `next` starts with `/` and not `//` or `/api/`. However, backslash bypasses (`/\evil.com`) and control characters should also be rejected in strict URL validation. |
| Secrets in client code | **Clean (confirmed)** | Only `VITE_PUBLIC_ORIGIN` in `apps/web/Dockerfile` and `DATARIS_API_ORIGIN` in `vite.config.ts` (server-side proxy config). Zero hardcoded keys/passwords. |
| Error message exposure | **Low risk / partial** | `AcquisitionPage.tsx:125` displays raw `result.detail.message`; `CatalogPages.tsx:207,211` and `ProjectStoragePage.tsx:81,95` render raw JSON responses; `OperationsPage.tsx:143` renders full `operation.failure` JSON object directly. Should sanitize/map structured fields without exposing internals. |
| Client authorization assumptions | **Documented properly** | Server remains authoritative; however `WorkspacePages.tsx:74` lets users click member remove button without checking `project:members` permission (server still rejects, poor UX). |
| `sessionStorage` stale hash | **Bug (P2)** | `AcquisitionPage.tsx:107` removes `upload:${projectId}` and `upload-name:${projectId}` on cancel, **omitting `upload-sha256:${projectId}`**. |
| External scripts / fonts | **Clean (confirmed)** | Zero external CDN scripts or Google Fonts; `Vazirmatn-Variable.woff2` is self-hosted. |
| Dependency risks | **Unverified** | `npm audit` was not run to avoid network/mutation side effects in this audit; pinned unusual/newer major versions (`vite 8.4.2`, `i18next 27.2.16`, `react-i18next 18.0.4`, `vitest 5.1.2`) should be periodically verified against lockfile integrity. |

---

## 10. Performance Audit

Measured directly from existing `apps/web/dist/` and `apps/web/public/`:

| Artifact | Raw Size | Gzip Size | Assessment |
|---|---|---|---|
| `dist/assets/index-BNzAwyFx.js` | **570 KB** | **168.8 KB** | **Single monolithic bundle** — zero route-level code splitting (`React.lazy`). All pages, `CatalogPages` (53 KB), `TransformationPage` (21 KB), `AcquisitionPage` (20 KB), and both full `i18n` dictionaries load upfront on `/sign-in`. |
| `dist/assets/index-CHml-pDp.css` | **31 KB** | **7.8 KB** | Small, though includes unused Tailwind base + duplicated/dead rules. |
| `public/branding/icon.png` | **400 KB** | — | **Severely oversized** for a 31×31 px / 48×48 px icon! Should be optimized SVG/WebP/PNG (<10 KB). |
| `public/branding/logo.png` | **447 KB** | — | **Severely oversized** (and unused in inspected TSX — only `icon.png` is referenced). |
| `public/fonts/Vazirmatn-Variable.woff2` | **109 KB** | — | Reasonable for a full Persian+Latin variable font; consider `preload` hint only when `lang="fa"`. |

**Runtime efficiency findings (source-level, Core Web Vitals not measured live):**
- **No search debouncing** in catalog/discovery inputs (`CatalogPages.tsx:163` fires an API call on **every keystroke** in `AssociationPanel`!).
- **Unconditional polling:** `CrawlResultsPage.tsx:14` polls every 5s forever; `useSystemStatus` polls every 15s even on background tabs (no `refetchIntervalInBackground: false`).
- **No table virtualization** (acceptable while paginated at 20–50 rows, needed later for exploration/profiling grids).
- **Large client-side SHA-256 loop:** `AcquisitionPage.tsx:10-29` implements SHA-256 in pure JS running on the main thread for files up to 100 MB (will block UI thread / spike INP on large files; should use Web Crypto `crypto.subtle.digest` when available or a Web Worker fallback!).
- **No `React.lazy` route splitting** or dynamic `i18n` locale loading.

---

## 11. Accessibility & Localization Audit

### 11.1 Accessibility (WCAG 2.2 AA — Source-Level, NOT full compliance claim)

- **Strengths (PRESERVE):** Semantic `<main>`, `<nav>`, `<header>`, `<aside>`, `<footer>`, `role="alert"`, `role="status"`, `aria-live="polite"`, `aria-current="page"`, `aria-expanded`, `prefers-reduced-motion: reduce`, explicit `<label>` wrapping on most inputs.
- **Deficiencies:**
  - **Missing `:focus-visible` rules** for `input`, `select`, `textarea`, `summary` (`styles.css:110`).
  - **Tiny font sizes:** 30 rules at `8px–10px` hurt readability & zoom usability.
  - **Missing `<dialog>` semantics & focus trap** (uses native `window.confirm()` or no confirmation at all).
  - **Profile popover** lacks Escape dismissal & focus restoration (`AppShell.tsx:87-92`).
  - **Icon/decorative contrast & color-only risk:** `.status-label` dots, `.connection-dot`, and `.boundary-mark` pair text on desktop, **but on mobile `<=680px` `.connection-state span:last-child` is hidden (`styles.css:309`)**, leaving **only a colored dot** to convey API connected/error state with no visible text label!
  - **Heading hierarchy breaks:** `StatusPage.tsx:62` jumps straight to `<h2>` with **no `<h1>` on `/overview`**.
  - **Touch targets < 44×44 px** on buttons, selects, and links at mobile widths.
  - **Duplicate/missing contrast in dark mode:** Undefined CSS vars and missing dark overrides cause unverified contrast ratios.

### 11.2 Localization & RTL/LTR

- **Strengths (PRESERVE):** Persian (`fa`) is default (`i18n.ts:39`); `document.documentElement.lang` & `dir` update reactively; local `Vazirmatn-Variable.woff2` loads without external requests; CSS logical properties used almost universally; `[dir="rtl"]` isolates `code`, `pre`, `input[type="url"]`, `input[type="email"]`, `.technical-value` with `direction: ltr; unicode-bidi: isolate;`; `.directional-icon` mirrors chevrons.
- **Deficiencies:**
  - **318 inline `fa ? ... : ...` / `i18n.language.startsWith('fa')` expressions** across 10 files (worst: `CatalogPages.tsx` 173, `TransformationPage.tsx` 61, `ProjectStoragePage.tsx` 48, `CrawlResultsPage.tsx` 26), bypassing `i18n.ts`.
  - **Inconsistent `Intl` formatting:** `ProjectStoragePage.tsx:117` calls `.toLocaleString()` without `i18n.language`; `SchedulesPage.tsx:43` calls `new Date(...).toLocaleString()` without locale; `OperationsPage.tsx:14` and `CatalogPages.tsx:144` properly pass `i18n.language` (note: Persian calendar option from `i18n.ts:48` `formatDate` is never used).
  - **Hardcoded English strings:** `AppShell.tsx:13-14,55,73` (`Pipelines`, `Products`, `WORKSPACE`, `Application foundation`), `OperationsPage.tsx:115` (`Operations`), `TransformationPage.tsx:35` (`rows`), `GoldStudioPage.tsx:19-20` (`Left key`, `Right key`, `Sampled observations`, `Exact engine metrics`), `AcquisitionPage.tsx:118` (`Session`), `ProjectStoragePage.tsx:68` (`Connected · capacity unknown`).
  - **Mixed-direction inline strings:** Concatenating UUIDs/hashes/paths inline with Persian sentences without `<bdi>` or `<code dir="ltr">` causes bidi reordering glitches (e.g., `AcquisitionPage.tsx:101`, `CatalogPages.tsx:155,164`).
  - **Initial HTML flash:** `index.html` starts with `lang="en" dir="ltr"` even though default app language is `fa`/`rtl`, causing a brief LTR→RTL layout flip before JS runs.

---

## 12. Verification Executed (Non-Destructive)

| Command / Check | Result | Evidence |
|---|---|---|
| `npm run typecheck` (`tsc -b --pretty false`) | **PASS** (exit 0) | No TypeScript errors across app & node configs |
| `npm run lint` (`eslint .`) | **PASS** (exit 0) | Zero ESLint errors or warnings |
| `npm run test` (`vitest run`) | **FAIL** (13 passed, **1 failed**) | `CatalogPages.test.tsx > transformation editor > previews against the API and saves a project recipe` throws `TypeError: Cannot read properties of undefined (reading 'filter')` at `TransformationPage.tsx:38` (plus Vite 8 config loader warning for `./mock-api` extension) |
| Bundle inspection (`apps/web/dist/assets`) | Measured | `index-BNzAwyFx.js`: 570 KB raw / 168.8 KB gzip; `index-CHml-pDp.css`: 31 KB raw / 7.8 KB gzip; `icon.png`: 400 KB; `logo.png`: 447 KB; `Vazirmatn-Variable.woff2`: 109 KB |
| OpenAPI contract count (`docs/frontend-handoff/openapi.json`) | Measured | 134 paths / 169 operations (`info.version: 0.1.0`) |
| Live Playwright responsive screenshots (320–1920px) | **UNAVAILABLE** | No system Chromium or Playwright browser binaries installed in container |
| `npm audit` / Live backend E2E / Core Web Vitals | **NOT RUN** | Out of scope / backend services not running in container |

---

## 13. Prioritized Findings Register

| ID | Priority | Classification | Affected Area | File / Evidence | Problem & Impact | Recommended Action | Verification |
|---|---|---|---|---|---|---|---|
| AUD-01 | **P0** | IMPROVE | Preview / Mock isolation | `apps/web/mock-api.ts`, `apps/web/vite.config.ts:8` | Auto-activates whenever `DATARIS_API_ORIGIN` is unset and serves fake healthy status, auth, operations, and writes with zero UI badge — violates operational transparency | Gate behind explicit opt-in flag + persistent `Preview / Simulated Data` banner + match OpenAPI response shapes (`state: 'available'`, `{ error }`) | Verified (source + HTTP check) |
| AUD-02 | **P1** | IMPROVE | Transformation Studio | `TransformationPage.tsx:38`, `CatalogPages.test.tsx` | Unguarded `silverOperations.data?.items.filter(...)` crashes component when response omits `items`; causes **only failing test** | Guard array access, validate response shape, fix test mock for `/operations`, and read capability endpoint instead of hardcoding disabled run text | Verified (`npm run test`) |
| AUD-03 | **P1** | IMPROVE | Security (URL XSS) | `CrawlResultsPage.tsx:20` | Renders untrusted backend `row.url` in `<a href>` with no `http:`/`https:` protocol allowlist | Create `safeExternalUrl()` utility enforcing `http:`/`https:` only and use `rel="noopener noreferrer"` | Verified (source) |
| AUD-04 | **P1** | REDESIGN | Design tokens & CSS | `apps/web/src/styles.css:8-73,75-105` | 7 undefined CSS variables (`--border`, `--surface`, `--foreground`, `--muted`, `--muted-foreground`, `--background`, `--color-muted`), incomplete dark mode, 30 rules at `8–10px` | Establish complete semantic token set (light + dark), raise minimum readable scale, define missing `.dataset-tabs`/`.dataset-summary` styles, remove dead rules | Verified (grep + screenshot) |
| AUD-05 | **P1** | IMPROVE | Destructive safeguards & UX | `OperationsPage.tsx:121`, `WorkspacePages.tsx:71`, `SchedulesPage.tsx:33,36`, `ProjectStoragePage.tsx:125,133`, `CatalogPages.tsx:185` | Uses native `window.confirm()` (breaks in iframes) or executes archive/delete/remove/reconcile immediately; `SchedulesPage` deletes on `"Cancel"` label | Introduce accessible in-app `ConfirmDialog` primitive; fix `"Cancel"` → `"Delete"`; replace `window.location.assign` with `navigate` | Verified (source) |
| AUD-06 | **P1** | CONSOLIDATE | API client & OpenAPI types | 9 files duplicating `csrf()`; `src/api/schema.ts` (0 imports) | Duplicated fetch/CSRF logic, inconsistent error parsing (`detail` vs `error`), zero usage of generated OpenAPI types | Create single `src/shared/api/client.ts` typed via `schema.ts` with centralized CSRF, 401 handling, and `{ error: { code, message } }` parsing | Verified (grep) |
| AUD-07 | **P1** | IMPROVE | Localization architecture | 10 files (318 inline `fa ?` expressions), `i18n.ts` | Bypassing `i18n.ts` with inline ternaries, hardcoded English labels, missing `<bdi>` around technical IDs, unlocalized `.toLocaleString()` | Migrate all inline strings to namespace-split i18n JSON/TS catalogs; wrap IDs/URLs/hashes in `<bdi dir="ltr">`; use `formatNumber`/`formatDate` consistently | Verified (grep) |
| AUD-08 | **P2** | IMPROVE | Storage state bug | `ProjectStoragePage.tsx:107,112` | Two distinct `<select>` fields (`Permit location` & `Project destinations`) share the same `storageId` state | Split into `permitStorageId` and `policyStorageId` | Verified (source) |
| AUD-09 | **P2** | REDESIGN | Monolithic files & code splitting | `CatalogPages.tsx` (53 KB), `TransformationPage.tsx` (21 KB), `AcquisitionPage.tsx` (20 KB), `router.tsx` | Single 570 KB JS chunk; minified single-line files difficult to review/maintain | Split feature modules + add `React.lazy` route splitting + `ErrorBoundary` | Verified (file size + dist) |
| AUD-10 | **P2** | REDESIGN | AppShell & workspace switcher | `AppShell.tsx:54`, `workspace-project-owner.png` | Label truncates to `Work...`; nav omits shipped routes (Transformations, Schedules, Crawls, Storage) | Redesign compact workspace/project switcher; align sidebar links to real routes and capability gates | Verified (screenshot + source) |
| AUD-11 | **P2** | REDESIGN | Overview page | `StatusPage.tsx`, `status-overview-desktop.png` | Generic 3-KPI-card + 2-box template; missing `<h1>` | Replace with compact orientation layout (real status strip + workspaces/recent context + capability boundaries) | Verified (screenshot + source) |
| AUD-12 | **P2** | IMPROVE | Branding & asset optimization | `public/branding/icon.png` (400 KB), `logo.png` (447 KB) | 847 KB of unoptimized PNGs for tiny icons | Replace with optimized SVG/WebP/PNG assets (<15 KB total) | Verified (`ls -lh`) |
| AUD-13 | **P2** | IMPROVE | Raw JSON UI dumps | `CatalogPages.tsx`, `OperationsPage.tsx`, `TransformationPage.tsx`, `ProjectStoragePage.tsx`, `CrawlResultsPage.tsx` | Evidence, preview diffs, failures, and recovery reports rendered as raw `<pre>JSON.stringify</pre>` | Build structured key-value inspectors, compact diff tables, and progressive disclosure raw-JSON toggles | Verified (source) |
| AUD-14 | **P2** | IMPROVE | Responsive tables & tablet | `styles.css:73,288-329` | `.catalog-table` uses `table-layout: fixed` @640px (crushes columns); `680px` drawer breakpoint cramps `768px` tablet; touch targets <44px | Switch mobile tables to contained horizontal scroll or prioritized columns; refine tablet breakpoint; enlarge mobile touch targets | Verified (source) |
| AUD-15 | **P2** | IMPROVE | Accessibility gaps | `styles.css:110,309`, `AppShell.tsx:87-92`, `StatusPage.tsx:62` | Missing `:focus-visible` on form controls; mobile connection status dot hides label; profile popover lacks Esc/outside click; missing `<h1>` on `/overview` | Add `:focus-visible` globally, keep accessible status text/aria-label, wire keyboard-accessible popovers, fix heading levels | Verified (source) |
| AUD-16 | **P2** | IMPROVE | Upload & acquisition UX | `AcquisitionPage.tsx:85,107,114-125` | Cancel misses `upload-sha256` cleanup; shared `dataset`/`source` across forms; main-thread JS SHA-256; URL (501) and Crawl (503) not clearly gated | Fix cleanup, isolate form state per tab, use Web Crypto API when available (worker fallback), gate URL/Crawl explicitly | Verified (source) |
| AUD-17 | **P2** | IMPROVE | Search debounce & polling | `CatalogPages.tsx:163`, `CrawlResultsPage.tsx:14`, `useSystemStatus.ts:8` | Keystroke API calls without debounce; unconditional 5s crawl polling; background status polling | Add 250–300ms debounce, disable idle crawl polling, set `refetchIntervalInBackground: false` | Verified (source) |
| AUD-18 | **P3** | IMPROVE | Routed schedules & orphan files | `SchedulesPage.tsx`, `apps/web/.cache-r04b3-upload.mjs`, `apps/web/apps/web/` | Unrouted page + stray test script directories | Decide whether to wire `SchedulesPage` into router; clean stray files after owner confirmation | Verified (source) |
| AUD-19 | **P3** | IMPROVE | Vite 8 import extension warning | `apps/web/vite.config.ts:3` | Missing `.ts` extension on `./mock-api` | Add explicit `.ts` extension when next touching config | Verified (`vitest run`) |
| AUD-20 | **P3** | BLOCKED | Missing OpenAPI UI domains | `openapi.json` (Quality 19, Pipelines 13, Products 7, Admin roles 1) | Backend contracts exist, UI pages not yet built; Requirements, Comments, and Full Lineage Graph have **no backend contract** | Sequence dedicated feature tasks for Quality, Pipelines, Products, and Admin; keep absent-contract items explicitly out of scope | Verified (`openapi.json` + docs) |
| AUD-21 | **P3** | PRESERVE | Core architecture & auth model | `IdentityProvider.tsx`, `Vazirmatn-Variable.woff2`, `styles.css` logical properties, `prefers-reduced-motion` | Sound foundation matching Dataris engineering rules | Keep cookie OIDC + CSRF + TanStack Query + local Vazirmatn + logical CSS + reduced-motion | Verified (source) |

---

## 14. Recommended Next Steps (Sequenced, Awaiting Approval)

1. **FE-002 — Preview Transparency, Safety Fixes & Baseline Green:**
   - Gate `mock-api.ts` behind explicit opt-in + clear `Simulated Preview` banner + OpenAPI shape fixes.
   - Fix `TransformationPage.tsx:38` crash (making `npm run test` 14/14 green).
   - Fix `CrawlResultsPage.tsx:20` URL validation, `ProjectStoragePage.tsx:107,112` state collision, `AcquisitionPage.tsx:107` cleanup, and `SchedulesPage` delete label/route decision.
2. **FE-003 — Design Token System & Shared UI Primitives:**
   - Define unified light/dark semantic tokens (color, typography scale, spacing, radius, motion, focus).
   - Build/upgrade accessible `Button`, `Dialog`/`ConfirmDialog`, `Badge`, `DataTable`, `Tabs`, `CopyButton`, `EmptyState`, `ErrorBoundary`, `PageHeader`.
   - Optimize `public/branding/*.png` assets.
3. **FE-004 — Typed API Client & Localization Refactor:**
   - Centralize `src/shared/api/client.ts` typed via `src/api/schema.ts` (replacing all 9 `csrf()` copies).
   - Migrate 318 inline `fa ?` expressions into clean `en`/`fa` locale catalogs and fix `index.html` / `<bdi>` / `Intl` formatting.
4. **FE-005 — AppShell, Overview & Core Pages Redesign:**
   - Refine `AppShell` (workspace/project switcher, real navigation, responsive drawer breakpoint), `StatusPage`, `WorkspacePage`/`ProjectPage`.
5. **FE-006 — Modularize Catalog, Dataset Detail & Engineering Workbench:**
   - Split `CatalogPages.tsx` (53 KB), `AcquisitionPage.tsx`, `TransformationPage.tsx`, `GoldStudioPage.tsx`, and add route-level `React.lazy`.
   - Replace raw JSON dumps with structured inspectors and diff tables.
6. **FE-007+ — New Backend-Supported Modules (separate tasks):**
   - Quality & Acceptance (`19` OpenAPI paths) → Pipelines (`13` paths) → Data Products & Publication Gate (`7` paths) → Platform Admin roles.

*FE-001 complete. Stopping here with zero source code changes, awaiting review and explicit approval for the next task.*
