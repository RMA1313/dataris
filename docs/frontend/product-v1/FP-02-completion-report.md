# FP-02 Completion Report — Application Shell, Information Architecture & Design System

**Package:** `FP-02` (`FB-005`)  
**Status:** `DONE` (automated verification passed; browser visual QA and live backend E2E remain `NOT VERIFIED` due to container environment limits)  
**Scope:** Strictly frontend (`apps/web` + `docs/frontend/product-v1/`). Zero backend, official API, database, infrastructure, auth, dependency, branch, worktree, commit, push, or deploy changes.  
**Next Package:** Stopped before `FP-03`.

---

## 1. What Was Implemented

| Area | Files | Real Behavior |
|---|---|---|
| **Declarative Navigation Registry** | `apps/web/src/shared/navigation/registry.ts` | Single typed `NAV_DESTINATIONS` registry covering all 7 Experience Profiles (`E01`–`E07`), availability states (`available`, `preview_only`, `requires_context`, `not_implemented`, `forbidden`), role-aware ordering, `resolveNavigation`, `resolveProjectContextTabs`, `isTechnicalId` (blocks raw UUID/slug titles), `resolveBreadcrumbs` (preserves `from=catalog` entry context), and `matchLayoutFamily`. |
| **Persian/English Search Normalizer** | `apps/web/src/shared/search/normalize.ts` | Normalizes Arabic/Persian Yeh/Kaf/Ta-Marbuta/Hamza, Persian & Arabic-Indic digits → Latin `0-9`, ZWNJ → space, combining diacritics, and repeated whitespace. Token-based `matchesSearchQuery` matches multi-word non-contiguous queries. |
| **UI Preferences Store** | `apps/web/src/shared/navigation/preferences.ts` | Non-sensitive `localStorage` preferences for sidebar `collapsed`, `density` (`comfortable` / `compact`), and user-scoped multi-role `experience` profile override. |
| **User-Scoped Quick Access** | `apps/web/src/shared/navigation/quickAccess.ts` | `dataris:prefs:quick-access:v1:<userId>` store with `togglePinnedItem`, `removePinnedItem`, `isItemPinned`, `recordRecentItem`, `clearRecentItems`, and `filterAuthorizedQuickAccess` to strip revoked/unauthorized workspaces & entities. |
| **Application Shell (`AppShell`)** | `apps/web/src/shared/layout/AppShell.tsx` | Role-aware sidebar (`Personal`, `Workspace`, `Project`, `Admin`), isolated `Customer` shell (`E07`) with zero internal nav, skip-to-main link, sidebar search trigger (`⌘K` / `Ctrl+K`), collapsible Pinned/Recent section, TopContextBar with accessible `Breadcrumb`, density toggle & experience switcher in profile popover, and `CommandPalette` (with compile-time guarded preview remote search). |
| **Command Palette** | `apps/web/src/shared/ui/CommandPalette.tsx` | Keyboard-first (`ArrowDown`/`ArrowUp`/`Enter`/`Escape`), focus restoration, Persian/English normalization, grouped results (`Recent`, `Navigation`, `Entities`), and abortable remote preview search. |
| **Contextual Inspector Panel** | `apps/web/src/shared/ui/InspectorPanel.tsx` | Logical-direction slide-over (`inset-inline-end: 0`), full-screen mobile adaptation, Escape handling, focus restoration, open-full-page link, and unsaved-changes confirmation guard (`dirty` prop). |
| **10 Semantic Layout Families** | `apps/web/src/shared/ui/PageContainer.tsx` | `editorial`, `dense`, `detail`, `board`, `timeline`, `workspace-full`, `spatial`, `canvas`, `focused-form`, `customer`. |
| **Breadcrumb, Toast & State Views** | `Breadcrumb.tsx`, `Toast.tsx`, `StateViews.tsx` | Accessible `<bdi>` breadcrumb with `aria-current="page"`, transient `aria-live="polite"` toast, `PermissionDeniedState`, and `UnavailableState`. |
| **Global Routes** | `apps/web/src/features/global/GlobalPages.tsx`, `apps/web/src/router.tsx` | Lazy routes `/my-work`, `/projects`, `/catalog`, `/sources` integrated with `PageContainer`, `InspectorPanel`, pin/unpin quick access, `Toast`, and Persian search. All preview endpoint literals gated strictly behind compile-time `IS_PREVIEW_BUILD` ternaries. |
| **Preview Read Endpoints** | `apps/web/mock-api.ts` | Read-only persona-scoped endpoints `GET /api/v1/_preview/assets`, `sources`, `projects`, and `tasks` (external personas receive `403` on internal endpoints). |
| **i18n & Design Tokens** | `apps/web/src/shared/i18n.ts`, `apps/web/src/styles.css` | Balanced EN/FA keys (`navigation`, `experience`, `customerNav`, `command`, `quickAccess`, `inspector`, `density`, `states`, `global`, `common`), `--density-*` tokens, `--topbar-height: 48px`, and FP-02 layout/component styles preserving the editorial aesthetic (`#f6f6f3`/`#ffffff`/`#0f6b56` light, `#111214`/`#17191c`/`#5db89b` dark, local `Vazirmatn`). |
| **FP-02 Test Suite** | `apps/web/src/shared/navigation/fp02.test.tsx` | 8 tests verifying E01–E07 ordering, E07 isolation, Connected Mode filtering, `requires_context`, human-readable breadcrumbs & UUID suppression, Persian normalization & token matching, quick access user isolation & revocation filtering, `CommandPalette`, `InspectorPanel` dirty-close guard, and 10 layout families. |

---

## 2. Preserved vs. Changed

- **Preserved intact:** Approved Home page (`StatusPage.tsx`), `Vazirmatn` font & light/dark palettes, FP-01 simulation engine (`src/preview/`), all existing routes, CSRF cookie reader (`src/shared/api/http.ts:24`), all 11 `runtime-mode.test.tsx` contracts, root `BACKLOG.csv` (`35` `DTR-*` items), and backend contracts (`openapi.json`).
- **Changed strictly for FP-02:** `AppShell.tsx`, `router.tsx`, `StateViews.tsx`, `i18n.ts`, `styles.css`, `mock-api.ts`, and `AppShell.test.tsx` (updated sidebar section assertion to account for the new `Personal` section alongside `Workspace`).

---

## 3. Experience Profiles (`E01`–`E07`) & Mode Matrix

- **Internal Profiles (`E01`–`E06`):** Share the internal shell with role-aware ordering across `Personal`, `Workspace`, and `Project` sections.
  - `E01` (Executive): Workspaces → Projects → Data Assets; project overview first.
  - `E02` (Data Architect): Data Assets → Source Atlas → Projects; project overview then catalog.
  - `E03` (Product/Delivery Lead): Projects → Data Assets → Workspaces; project overview, catalog, products/processing.
  - `E04` (Data Engineer): Projects → Data Assets → Source Atlas; acquisition/processing surfaced early.
  - `E05` (Quality/Governance): Quality (#1) ahead of Overview (#2) inside project context.
  - `E06` (Operator): Operations (#1) and Storage (#2) ahead of Overview (#3) inside project context.
- **External Profile (`E07` — Customer):** Completely isolated shell (`is-customer-shell`) with zero internal `Personal`, `Workspace`, `Project`, or `Admin` links and zero `CommandPalette` / quick access leakage.
- **Connected Mode vs. Preview Mode:**
  - `available` in both modes: `/overview`, `/workspaces`, `/projects` (aggregates accessible workspaces without fake endpoints), `/catalog` (honest `UnavailableState` in Connected Mode when org-wide API is absent), `/admin`, and project-scoped routes when context is active.
  - `preview_only`: `/my-work`, `/sources` (hidden from Connected Mode navigation; honest `UnavailableState` if visited directly).
  - `not_implemented`: future destinations remain hidden from Connected Mode navigation.

---

## 4. Verification Results

| Check | Result | Details |
|---|---|---|
| `npm run typecheck --workspace=apps/web` | **PASS** | Fixed `InspectorPanel.tsx` `ButtonVariant` (`danger` → `destructive`). |
| `npm run lint --workspace=apps/web` | **PASS** | 0 errors (resolved `prefer-const`, ref cleanup warning, and React Compiler `set-state-in-effect` rules in `AppShell`, `CommandPalette`, `InspectorPanel`, and `normalize.ts`). |
| `npm run test --workspace=apps/web` | **PASS** | **20/20 test files passed, 85/85 tests passed** (incl. `fp02.test.tsx` 8/8, `preview.test.ts` 10/10, `runtime-mode.test.tsx` 11/11, `AppShell.test.tsx` 3/3, `i18n.test.ts` 4/4). |
| `npm run build --workspace=apps/web` | **PASS** | Built in 1.46s (`index-uUND0en-.js` 786.42 kB / gzip 236.02 kB vs FP-01 753.08 kB / gzip 226.99 kB; `index-DWowaqG0.css` 83.65 kB / gzip 15.20 kB vs FP-01 72.42 kB / gzip 13.44 kB; lazy `GlobalPages-b6nNdQTW.js` 15.05 kB / gzip 3.70 kB). |
| Connected `dist/` Preview Leak Audit | **PASS** | **0 hits** for `src/preview`, `PreviewControlPopover`, `CustomerPreviewView`, `_preview/`, `سازمان داده‌پژوهی`, `پژوهشکده توسعه صنعتی آریا`, `src-drift-01`, `asset-shared-01`, `یادداشت داخلی` after gating `GlobalPages.tsx` endpoint literals behind `IS_PREVIEW_BUILD`. |
| CSRF Reader Audit | **PASS** | Single reader in `apps/web/src/shared/api/http.ts:24` (plus unit test). |
| Brand Spelling Audit (`داتاریس`) | **PASS** | 0 hits in app code (only negative assertion in `preview.test.ts:102`). |
| Nested `<main>` Audit | **PASS** | 0 nested `<main>` tags (single shell `<main id="main-content">` in `AppShell.tsx:761`). |
| `mock-api` Import Audit | **PASS** | Zero runtime imports in Connected Mode `src/` (only test import in `runtime-mode.test.tsx` and type comment in `preview/domain/types.ts`). |

### Explicitly NOT VERIFIED (Environment Limitations)
- **Browser Visual QA (320px–1920px, RTL/LTR screenshots, keyboard focus visuals):** `NOT VERIFIED` — no Chromium/Playwright binary available in container.
- **Live Backend E2E Integration:** `NOT VERIFIED` — no live Dataris backend running in container.

---

## 5. Manual Verification Routes

- `/overview`, `/my-work`, `/projects`, `/catalog`, `/sources`, `/workspaces`, `/admin`
- Command Palette: `Ctrl+K` / `Cmd+K` (test Persian normalization such as `کیفیت ۱۲`, `پروژه ها`, `٠٥`)
- Profile menu: density toggle (`comfortable` ↔ `compact`), experience profile switcher (`E01`–`E06`)
- Sidebar: collapse/expand persistence, Pinned & Recent quick access per persona
- Preview control popover: switch between internal persona and Customer A / Customer B (`E07` isolation)

---

## 6. Deferred Items (FP-03+)

- Full org/team/capacity management (`FP-03`), role-specific personal homes (`FP-04`), task boards/timelines (`FP-05`), rich Source Atlas & Catalog dossiers (`FP-06`/`FP-07`), and full Customer Portal (`FP-15`).
- Minor informational Vite warning: 8 extensionless import warnings under `src/preview/` from `configLoader: 'native'` (non-blocking, tracked for cleanup if desired).
