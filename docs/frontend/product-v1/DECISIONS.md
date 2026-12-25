# DECISIONS — Dataris Product Baseline v1.0 (Frontend)

| ID | Date | Decision | Rationale |
|---|---|---|---|
| **DEC-001** | 2026-12-23 | Keep existing `apps/web` Vite middleware (`mock-api.ts`) as the authoritative host for the Preview simulation engine | Zero new dependencies, guarantees `apps/web/dist` connected builds never bundle simulation fixtures, preserves all 11 existing `runtime-mode.test.tsx` contracts |
| **DEC-002** | 2026-12-23 | Lazy-load `PreviewControlPopover` inside static `__DATARIS_PREVIEW_MODE__ === true` guard in `PreviewBadge` | Rollup statically eliminates the control UI from connected production bundles |
| **DEC-003** | 2026-12-23 | Store preview-only control APIs under `/api/v1/_preview/*` inside `mock-api.ts` only | Clearly separates simulation controls from official OpenAPI paths; never called in Connected Mode |
| **DEC-004** | 2026-12-23 | Use **explicit allowlist projection** for external customer personas (`E07`) | Eliminates accidental leakage of internal fields, costs, notes, file paths, and other customers' entities |
| **DEC-005** | 2026-12-23 | Maintain `FRONTEND_BACKLOG.csv` independently of root backend `BACKLOG.csv` (`DTR-*`) | Prevents identifier collisions and preserves backend-owned backlog authority |
| **DEC-006** | 2026-12-23 | Model AI training/eval as cross-cutting `aiUsage` facet on assets rather than double-counting | Preserves exact 80-asset modality distribution (`27+15+12+8+6+5+4+3=80`) while covering all 12 modalities |
| **DEC-007** | 2026-12-23 | Model project `type`, `phase`, `executionStatus`, `scheduleStatus`, and `acceptanceStatus` as 5 independent fields | Prevents misleading overloaded status enums |
| **DEC-008** | 2026-12-23 | Return `'unavailable'` for metrics lacking valid evidence (never `0%` or `100%`) | Ensures honest operational transparency |
| **DEC-009** | 2026-12-23 | Drive sidebar, Command Palette, breadcrumbs, and layout family matching from one declarative `NAV_DESTINATIONS` registry | Single source of truth prevents route drift across E01–E07 profiles and isolates E07 customer navigation |
| **DEC-010** | 2026-12-23 | Adopt 10 semantic layout families (`PageContainer`) plus user-selectable `comfortable`/`compact` density tokens | Supports editorial, dense, detail, spatial, canvas, and customer views consistently without nested box clutter |
| **DEC-011** | 2026-12-23 | Scope pinned & recent quick access and experience overrides by `userId` and filter against authorized entity IDs | Prevents cross-persona leakage on shared browsers and strips revoked resources automatically |
| **DEC-012** | 2026-12-23 | Gate all `/api/v1/_preview/*` endpoint literals behind compile-time `__DATARIS_PREVIEW_MODE__` ternaries in `GlobalPages.tsx` | Guarantees Connected Mode production builds (`apps/web/dist`) contain zero `_preview/` references |
| **DEC-013** | 2026-12-24 | Gate all FP-03 `/_preview/org/*` URLs behind `IS_PREVIEW_BUILD` in `organization-api.ts` and render `UnavailableState` in Connected Mode | Keeps `apps/web/dist` leak-free (0 `_preview/` hits) while presenting honest preview-only availability to Connected Mode users |
| **DEC-014** | 2026-12-24 | Model skills with ordinal proficiency (nullable for unknown), capacity from calendar working days with single base hours per person, and exclude cancelled allocations | Prevents misleading numeric skill scores, double-counting across multi-team members, and divide-by-zero on inactive users |
| **DEC-015** | 2026-12-24 | Require atomic transfer/offboarding without auto-restoring revoked roles upon reactivation and block revoking the last active `org_admin` | Preserves least-privilege security and accountability history across member lifecycle changes |

