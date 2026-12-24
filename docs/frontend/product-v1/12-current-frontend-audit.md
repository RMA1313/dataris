# 12 — Current Frontend Audit (Verified Baseline)

## Repository & Environment Status
- **Workspace root:** `/app/applet` (`git` repository is **not** initialized in this container; `git status` / `git branch` returned `not a git repository`).
- **Frontend app:** `apps/web/` (`@dataris/web@0.1.0`), managed via npm workspace at repo root.
- **OpenAPI contract:** `docs/frontend-handoff/openapi.json` — OpenAPI `3.1.0`, info version `0.1.0`, **134 paths / 169 operations**.
- **Backend backlog:** `BACKLOG.csv` — 35 `DTR-*` items (left completely untouched).

## Verified Stack & Versions (`apps/web/package.json`)
- **Runtime:** Node.js `>=22.13.0` (`npm`)
- **UI:** `react ^19.0.0`, `react-dom ^19.0.0`, `react-router-dom ^7.1.1`, `lucide-react ^0.468.0`
- **State / Data:** `@tanstack/react-query ^5.62.8`
- **i18n:** `i18next ^27.2.16`, `react-i18next ^18.0.4` (FA default + EN, 100% key parity tested)
- **Build / Quality:** `vite ^8.4.2`, `typescript ~5.7.2`, `vitest ^5.1.2`, `eslint ^10.17.0`, `tailwindcss ^3.4.17`
- **Contract / E2E tooling:** `openapi-typescript 7.10.1` (`src/api/schema.ts`), `@playwright/test 1.66.0` (browser binaries **not installed** in this container)

## Runtime Modes (Verified in `apps/web/runtime-mode.ts` & `vite.config.ts`)
- **Connected (default in `apps/web`):** `npm run dev` proxies `/api` to `DATARIS_API_ORIGIN` (default `http://127.0.0.1:8000` in dev only). Zero mocks.
- **Preview (explicit opt-in):** `DATARIS_PREVIEW_MODE=true` mounts `apps/web/mock-api.ts` middleware in Vite dev/preview server. Rejected during `vite build` and rejected if combined with `DATARIS_API_ORIGIN`.
- **Client guard:** `apps/web/src/shared/runtime.ts` exports `isPreviewMode()` backed strictly by compile-time `__DATARIS_PREVIEW_MODE__`. Never reads URL params, `localStorage`, or `VITE_*`.

## Preserved Existing Capabilities
- Auth/session shell & CSRF consolidated in `src/shared/api/http.ts` (`getCsrfToken()`)
- Home page (`StatusPage.tsx`) — approved editorial minimalism reference
- 3-tier `AppShell.tsx` navigation, `WorkspaceMark`, dual light/dark themes, local `Vazirmatn` font
- Workspaces & Projects (`WorkspacePages.tsx`, including `PATCH` and `POST /archive`)
- Catalog (`CatalogPages.tsx`), Acquisition (`AcquisitionPage.tsx`), Storage (`ProjectStoragePage.tsx`)
- Transformations (`TransformationPage.tsx`), Gold Studio (`GoldStudioPage.tsx`), Pipelines (`PipelinesPage.tsx`), Schedules (`SchedulesPage.tsx`)
- Operations (`OperationsPage.tsx`), Crawl Results (`CrawlResultsPage.tsx`)
- Quality & Acceptance (`QualityPage.tsx`), Data Products (`ProductsPage.tsx`), Administration (`AdminPage.tsx`)
- Shared UI primitives (`PageHeader`, `Dialog`, `ConfirmDialog`, `SectionTabs`, `SubNav`, `LifecycleSubNav`, `StateViews`, `CopyIdButton`, `PreviewBadge`, `RouteBoundary`)

## Pre-FP-01 Baseline Verification Results
Executed immediately prior to FP-00/FP-01:
- `npm run typecheck --workspace=apps/web` — **PASS**
- `npm run lint --workspace=apps/web` — **PASS** (0 errors, 0 warnings)
- `npm run test --workspace=apps/web` — **PASS** (18/18 files, 67/67 tests)
- `npm run build --workspace=apps/web` — **PASS** (`dist/assets/index-CDg-LfWr.css` 67.37 kB / gzip 12.68 kB; `index-*.js` 750.40 kB / gzip 226.10 kB)
- Static security/mock/CSS/main audits — **0 hits / 0 missing vars / 0 nested `<main>`**
- Live browser visual QA & live backend E2E — **NOT VERIFIED** (no Chromium or live API in container)
