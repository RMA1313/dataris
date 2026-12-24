# Dataris WP-02 Completion Report (FE-004 through FE-009)

**Date:** 2026-12-23  
**Scope:** Frontend engineering stabilization in `apps/web` and `docs/`. No backend changes, no OpenAPI spec edits, no new npm dependencies, no visual redesign, and no WP-03 work started.

---

## 1. Executive Summary

WP-02 (`FE-004` through `FE-009`) stabilized the Dataris frontend engineering foundation across security safeguards, consolidated API/CSRF/contract handling, full EN/FA internationalization parity and bidirectional isolation, state and resource lifecycle correctness, modular architecture and asset performance, and automated regression coverage.

All static and unit checks pass cleanly (`typecheck` PASS, `lint` PASS with 0 errors and 0 warnings, `test` 12/12 files / 50/50 PASS, `build` PASS in 1.23s). Main entry JS chunk size decreased from **882.53 kB** (`244.48 kB` gzip) to **712.32 kB** (`216.52 kB` gzip) across **18 chunks**, and total branding PNG payload decreased from **847 KB** to **64 KB** (**-92.4%**).

---

## 2. Workstream Status (FE-004 – FE-009)

| Task | Scope | Status |
|---|---|---|
| FE-004 | Security & operational safeguards (URL safety, `ConfirmDialog`, destructive confirmations, dependency audit) | **RESOLVED** (dev-only `parse5` advisory documented below) |
| FE-005 | Consolidated API client, single CSRF reader, OpenAPI schema types, runtime envelope validation, workspace-scoped query keys | **RESOLVED** |
| FE-006 | EN/FA i18n parity, terminology glossary, locale-aware formatters, `<bdi dir="ltr">` / logical CSS bidirectional isolation | **RESOLVED** |
| FE-007 | Split storage selection state, `upload-sha256` cleanup, `AbortController` & project-switch reset, `useSearchParams()` handoff | **RESOLVED** |
| FE-008 | `React.lazy` route splitting + `RouteErrorBoundary`, `CatalogPages.tsx` decomposition, branding PNG optimization, CSS tokens, mobile readability | **RESOLVED** |
| FE-009 | Full verification, mock-isolation re-check, grep audits, handoff README update, consolidated report | **RESOLVED** (live browser & live backend marked `UNVERIFIED`) |

---

## 3. Key Findings and Fixes

- **Unsafe external URL rendering & open redirects (`FE-004`):** `CrawlResultsPage` rendered candidate URLs directly as clickable links and passed raw URLs to the acquisitions handoff query. Fixed via `safeExternalUrl()` (allowing `http:`/`https:` only, always with `rel="noopener noreferrer"`) and `safeInternalPath()` in `IdentityPages.tsx`.
- **Native `window.confirm()` & misleading schedule delete label (`FE-004`):** Replaced native browser confirm dialogs with an accessible bilingual `ConfirmDialog` (`role="alertdialog"`, `aria-modal="true"`, Escape to cancel, initial focus on Cancel, disabled while `pending`). Fixed `SchedulesPage` delete action label from `Cancel` to `Delete schedule` with confirmation. Added confirmation dialogs across `OperationsPage`, `TransformationPage`, `AssetStorageManagement`, `CatalogRecordControls`, `ProjectStoragePage`, `WorkspacePages`, and `AcquisitionPage`.
- **Duplicated CSRF cookie readers (`FE-005`):** Eliminated all duplicated `dataris_csrf=` readers across feature files; only `apps/web/src/shared/api/http.ts` (`getCsrfToken()`) now reads the cookie.
- **Unvalidated API responses & cache key leakage (`FE-005`):** Integrated `src/api/schema.ts` OpenAPI types in `status.ts`, `operations-api.ts`, `transformations-api.ts`, and `IdentityProvider.tsx`; enforced `isItemsEnvelope`, `isPaginatedEnvelope`, and `isTotalPaginatedEnvelope` guards with safe `Array.isArray(...)` checks; scoped query keys with `workspaceId` in `SchedulesPage` and `WorkspacePages`.
- **Inline copy & RTL/LTR mixing (`FE-006`):** Migrated inline UI copy ternaries into `apps/web/src/shared/i18n.ts` (strict `fa: typeof en` parity enforced by TypeScript and `i18n.test.ts`), added `shared/format.ts` locale-aware formatters, isolated technical identifiers/URLs/hashes with `<bdi dir="ltr">` / `dir="ltr"`, and added the canonical EN/FA glossary to `docs/frontend-handoff/README.md`.
- **Shared state & upload lifecycle defects (`FE-007`):** Split shared `storageId` in `ProjectStoragePage` into `permitStorageId` and `destinationStorageId` (resetting scope cleanly on workspace/project/purpose change without cascading `useEffect` state updates). Fixed `AcquisitionPage` `clearStoredSession()` to remove `upload-sha256:${projectId}`, added `AbortController` + generation counter + unmount/file-change/project-change abort/reset, and replaced manual query parsing with `useSearchParams()`.
- **Oversized monolith, single bundle, oversized PNGs, and undefined CSS vars (`FE-008`):** Split `CatalogPages.tsx` (53 KB) into cohesive modules, enabled `React.lazy` route splitting with `RouteLoadingFallback` and `RouteErrorBoundary`, optimized `icon.png` and `logo.png` while preserving aspect ratios and leaving `Vazirmatn-Variable.woff2` untouched, defined all previously missing CSS variables (`--border`, `--surface`, `--surface-subtle`, `--foreground`, `--muted`, `--muted-foreground`, `--background`, `--primary`, `--color-border`, `--color-muted`) for light and dark themes, converted `.version-indicator` to logical margins, and improved mobile `.topbar` / `.app-footer` readability.

---

## 4. Security Summary (FE-004)

- **URL/Redirect guards:** `shared/security/url.ts` blocks `javascript:`, `data:`, `vbscript:`, `file:`, `ftp:`, protocol-relative (`//`), and malformed URLs/paths.
- **DOM/execution safety audit:** `0` occurrences of `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `eval(`, or `new Function` in `apps/web/src/`.
- **Native dialogs & imperative navigation audit:** `0` runtime calls to `window.confirm()` or `window.location.assign()` in `apps/web/src/` (only a JSDoc comment in `ConfirmDialog.tsx`).
- **CSRF handling:** Single authoritative `getCsrfToken()` reader in `shared/api/http.ts`; attached on mutating HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`) for same-origin requests.
- **Dependency audit (`bun audit`, read-only):** 1 high **devDependency-only** advisory reported: `parse5@7.3.0` (`workspace:@dataris/web > jsdom > parse5`, `GHSA-wp8c-jm64-5g84`, DoS). Zero production runtime exposure. No lockfile changes or `bun audit fix` executed.

---

## 5. API Architecture Summary (FE-005)

- **Shared transport:** `apps/web/src/shared/api/http.ts` exports `apiRequest<T>`, `getCsrfToken()`, `ApiError`, `isRecord`, `isItemsEnvelope`, `isPaginatedEnvelope`, and `isTotalPaginatedEnvelope`.
- **OpenAPI integration:** `src/api/schema.ts` types are imported by `shared/api/status.ts`, `features/operations/operations-api.ts`, `features/transformations/transformations-api.ts`, and `features/identity/IdentityProvider.tsx`.
- **Feature-specific error preservation:** `operationApi()` preserves exact `operations.forbidden`, `operations.notFound`, `operations.conflict`, and `operations.requestFailed` messages via `statusMessages`.
- **Raw `fetch` exceptions (intentional):** `AcquisitionPage.tsx` keeps `fetch` with `getCsrfToken()` for chunked binary `PATCH` upload streaming (`Upload-Offset` / `Content-Length`) and the crawl POST route that surfaces backend closed-gate JSON detail messages on non-2xx responses.

---

## 6. Internationalization & Bidirectional Summary (FE-006)

- **Parity:** `en` and `fa` bundles in `apps/web/src/shared/i18n.ts` enforce structural equality (`const fa: typeof en`) and interpolation placeholder parity via `i18n.test.ts`.
- **Formatting:** `apps/web/src/shared/format.ts` provides `formatCount`, `formatBytes`, `formatPercent`, and `formatDateTime` with safe empty/invalid handling.
- **Remaining `startsWith('fa')` occurrences (4 structural, 0 UI copy):**
  1. `shared/format.ts:4` — locale normalizer helper.
  2. `features/identity/IdentityPages.tsx:19` — `locale=` query parameter on `/api/v1/auth/login`.
  3. `features/operations/OperationsPage.tsx:29` — selects translated FA status label vs server-provided EN `status_label`.
  4. `features/gold/GoldStudioPage.tsx:142` — explicit `dir` attribute.
- **Glossary:** Added canonical 15-term EN/FA domain terminology table to `docs/frontend-handoff/README.md`.

---

## 7. State & Lifecycle Summary (FE-007)

- `ProjectStoragePage.tsx`: Independent `permitStorageId` and `destinationStorageId` state; resets cleanly on workspace/project scope change via render-time key comparison (no cascading `useEffect` `setState`); `destinationStorageId` resets inline when `purpose` changes; `busy` guard covers all forms and mutations.
- `AcquisitionPage.tsx`: `clearStoredSession()` removes `upload:${projectId}`, `upload-name:${projectId}`, and `upload-sha256:${projectId}`; `AbortController` + generation ref aborts stale hashing/upload work on unmount, file change, and project switch; `useSearchParams()` replaces manual URL parsing; candidate handoff fields sync cleanly during render when search params change.
- `SchedulesPage.tsx`: Kept intentionally unrouted; query keys scoped by `[workspaceId, projectId]`; `busy` guard and explicit error messages on create/update/delete.

---

## 8. Performance & Bundle Comparison (FE-003 Baseline vs WP-02)

| Metric | FE-003 Baseline | WP-02 Verified | Change |
|---|---:|---:|---:|
| JS chunks in `dist/assets/` | 1 | 18 | +17 route/shared chunks |
| Main entry JS (`index-*.js`) | 882.53 kB (`244.48 kB` gzip) | 712.32 kB (`216.52 kB` gzip) | **-170.21 kB (-19.3%) / -27.96 kB gzip (-11.4%)** |
| CSS (`index-*.css`) | 32.37 kB (`7.97 kB` gzip) | 33.79 kB (`8.26 kB` gzip) | +1.42 kB (ConfirmDialog, route fallback, theme vars) |
| `public/branding/icon.png` | 400 KB (`1254×1254`) | 11 KB (`192×192`) | **-389 KB (-97.2%)** |
| `public/branding/logo.png` | 447 KB (`2172×724`) | 53 KB (`640×213`) | **-394 KB (-88.2%)** |
| Total branding PNGs | 847 KB | 64 KB | **-783 KB (-92.4%)** |
| `public/fonts/Vazirmatn-Variable.woff2` | 109 KB | 109 KB | Unchanged |
| `CatalogPages.tsx` source size | 53 KB | 22 KB (+ 4 cohesive modules) | Split cleanly |
| Undefined CSS custom properties | 8 (`--border`, `--surface`, `--surface-subtle`, `--foreground`, `--muted`, `--muted-foreground`, `--background`, `--primary`) | **0** | Resolved |
| Vite production build time | 1.32s (1,668 modules) | 1.23s (1,678 modules) | -0.09s |

---

## 9. Modified and Added Files

**Shared foundation (`apps/web/src/shared/`):**
- Added: `security/url.ts`, `security/url.test.ts`, `api/http.ts`, `api/http.test.ts`, `format.ts`, `ui/ConfirmDialog.tsx`, `ui/ConfirmDialog.test.tsx`, `ui/RouteBoundary.tsx`
- Updated: `i18n.ts`, `i18n.test.ts`, `ui/Button.tsx`, `api/status.ts`, `layout/AppShell.tsx`

**Features & routing (`apps/web/src/`):**
- Updated: `router.tsx`, `styles.css`
- Updated: `features/identity/IdentityProvider.tsx`, `features/identity/IdentityPages.tsx`
- Updated: `features/operations/operations-api.ts`, `features/operations/OperationsPage.tsx`, `features/operations/OperationsPage.test.tsx`, `features/operations/CrawlResultsPage.tsx`
- Updated: `features/transformations/transformations-api.ts`, `features/transformations/TransformationPage.tsx`
- Updated: `features/catalog/CatalogPages.tsx`, `features/catalog/SchedulesPage.tsx`, `features/catalog/AcquisitionPage.tsx`
- Added (Catalog split): `features/catalog/catalog-api.ts`, `features/catalog/AssetEngineeringWorkspace.tsx`, `features/catalog/AssetStorageManagement.tsx`, `features/catalog/CatalogRecordControls.tsx`
- Updated: `features/projects/ProjectStoragePage.tsx`, `features/projects/WorkspacePages.tsx`, `features/gold/GoldStudioPage.tsx`

**Assets & documentation:**
- Optimized: `apps/web/public/branding/icon.png`, `apps/web/public/branding/logo.png`
- Updated: `docs/frontend-handoff/README.md`
- Added: `docs/frontend/wp-02-completion-report.md`

---

## 10. New and Updated Tests

- **Updated:** `features/operations/OperationsPage.test.tsx` (interacts with `ConfirmDialog` `role="alertdialog"` instead of `window.confirm` stub).
- **Extended:** `shared/i18n.test.ts` (adds `formatCount`, `formatBytes`, `formatPercent`, `formatDateTime` checks).
- **Added (7 files, 18 new tests):**
  - `shared/security/url.test.ts` (5 tests)
  - `shared/api/http.test.ts` (5 tests)
  - `shared/ui/ConfirmDialog.test.tsx` (3 tests)
  - `features/operations/CrawlResultsPage.test.tsx` (1 test)
  - `features/catalog/SchedulesPage.test.tsx` (1 test)
  - `features/projects/ProjectStoragePage.test.tsx` (1 test)
  - `features/catalog/AcquisitionPage.test.tsx` (2 tests)

---

## 11. Exact Verification Results

| Command / Check | Result |
|---|---|
| `npm run typecheck --workspace=apps/web` (`tsc -b --pretty false`) | **PASS** (exit 0) |
| `npm run lint --workspace=apps/web` (`eslint .`) | **PASS** (exit 0, 0 errors, 0 warnings) |
| `npm run test --workspace=apps/web` (`vitest run`) | **PASS** (**12/12 files, 50/50 tests**, 9.81s) |
| `npm run build --workspace=apps/web` (`tsc -b && vite build`) | **PASS** (exit 0, 1.23s, 1,678 modules, 18 JS chunks) |
| FE-002 dist mock-isolation grep (`apps/web/dist/`) | **PASS** (0 matches for `mock-api`, `mockDatarisApi`, `DATARIS_PREVIEW_MODE`, `__datarisMock`, `preview.synthetic`) |
| CSRF reader audit (`dataris_csrf` in `apps/web/src/`, excl. tests) | **PASS** (1 match only: `src/shared/api/http.ts:24`) |
| `window.confirm` / `window.location.assign` audit | **PASS** (0 runtime calls) |
| Unsafe DOM/exec audit (`dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `eval(`, `new Function`) | **PASS** (0 matches) |
| Undefined CSS variable audit | **PASS** (0 missing after defining `--primary`) |
| `bun audit` (read-only) | **1 high dev-only advisory** (`parse5@7.3.0` via `jsdom`; 0 production runtime exposure) |

*(Note: `src/styles.css` received `--primary` after `typecheck`/`lint`/`test` passed; `build`, dist mock-isolation, and CSS variable audit were re-run cleanly after that CSS-only edit.)*

---

## 12. Remaining Risks, Blockers, and Unverified Behavior

- **Unverified — Live Browser / Responsive Visual Audit:** No Chromium/Playwright browser binaries are installed in this container. Visual rendering, keyboard focus rings, dark/light contrast, and responsive layouts across 320px–1920px viewports in both RTL (`fa`) and LTR (`en`) remain `UNVERIFIED`.
- **Unverified — Connected Operational Backend E2E:** No live Dataris backend, Keycloak, PostgreSQL, or Airflow stack is running in this environment. Real cookie sessions, CSRF round-trips, chunked file uploads, and Airflow-backed Silver/Gold submissions remain `UNVERIFIED`.
- **Partially Resolved — Main Entry Bundle Size:** While main entry JS dropped from `882.53 kB` to `712.32 kB`, Vite still notes the main chunk exceeds `500 kB` (shared vendor libraries: React, TanStack Query, React Router, i18next). Manual chunk splitting can be evaluated in a future pass if needed.
- **Deferred — Dev-only `parse5` Advisory:** `GHSA-wp8c-jm64-5g84` affects `jsdom > parse5@7.3.0` in dev/test only; resolve during a scheduled dependency refresh (`bun audit fix` intentionally omitted in WP-02).
- **Deferred — Visual Redesign & `SchedulesPage` Routing:** Intentionally out of scope for WP-02; `SchedulesPage` remains unrouted pending product approval and backend readiness.

---

## 13. Readiness Assessment

- **Frontend Engineering Baseline:** **READY** — Secure, modular, bilingual, runtime-validated, and covered by 50/50 passing automated tests with zero typecheck/lint errors and clean mock isolation.
- **Visual Design / UX Phase (WP-03):** **READY TO BEGIN** — CSS tokens, logical layout utilities, accessible `ConfirmDialog`, and modular feature boundaries are in place.
- **Connected Backend Integration:** **UNVERIFIED** — Requires running against the live Dataris API stack.
- **Production Release:** **NOT READY** — Pending live browser RTL/LTR QA, connected backend E2E verification, Airflow worker readiness gates, and scheduled dev dependency maintenance.

---

*End of WP-02. Work stopped before WP-03 as requested.*
