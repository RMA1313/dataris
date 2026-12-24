# 14 — Integrated Preview Simulation Architecture

## Layered Design
```
Presentation Layer (React Pages + PreviewBadge/PreviewControlPopover)
        ↓
Use Cases / View Models (TanStack Query, existing hooks)
        ↓
Typed Domain Contracts (src/api/schema.ts + @proposed v1 types in src/preview/domain/types.ts)
        ↓
Application Boundary (Runtime Mode Switch: __DATARIS_PREVIEW_MODE__)
   ├── Connected Mode: src/shared/api/http.ts (CSRF, cookie auth) → Live Backend /api/v1
   └── Preview Mode:   apps/web/mock-api.ts (Vite dev/preview middleware) → PreviewSimulationEngine
                              ├── seed/world.ts (deterministic base world, exact counts)
                              ├── scenarios/index.ts (22 overlays on base world)
                              ├── permissions/access.ts (scopes + external allowlist projections)
                              ├── selectors/index.ts (scoped reads + 7 independent metrics)
                              ├── commands/index.ts (validated mutations + activity events)
                              └── validation/integrity.ts (referential/temporal/DAG validator)
```

## Non-Negotiable Isolation Guarantees
1. **Explicit opt-in only:** Activated strictly via `DATARIS_PREVIEW_MODE=true` during Vite `serve` (`apps/web/runtime-mode.ts`). Never via URL, query string, `localStorage`, or `VITE_*`.
2. **Build-time exclusion:** `vite build` refuses `DATARIS_PREVIEW_MODE=true` and sets `__DATARIS_PREVIEW_MODE__ = false`. `PreviewControlPopover` is dynamically imported only inside `if (isPreviewMode())`, so Rollup excludes all preview simulation UI and seed data from connected production bundles (`apps/web/dist`).
3. **Zero fallback:** Connected Mode never falls back to preview fixtures on error.
4. **Separate control namespace:** Preview-only control routes live under `/api/v1/_preview/*` inside `mock-api.ts` (`state`, `persona`, `scenario`, `reset`, `portal`) and are never called in Connected Mode.
5. **Preserved OpenAPI contract compatibility:** All existing `mock-api.ts` contract assertions (`runtime-mode.test.tsx`, `501`/`503` gates, `422`/`404` envelopes, `X-Dataris-Preview: true`) remain intact.
6. **Cache & navigation isolation on persona switch:** Switching persona cancels in-flight React Query requests, clears the query cache, and resets unauthorized workspace/project routes to `/overview` so no stale data flashes.

## Persistence Policy
- Authoritative preview state resides in the server-side `mock-api.ts` simulation engine memory for the active Vite dev/preview session (survives browser reloads & route changes!).
- A schema-versioned `persistence.ts` helper provides safe optional client-side snapshot validation/reset (`dataris:preview:v1` namespace) strictly decoupled from preview activation (corrupt or mismatched snapshots fall back safely to the deterministic seed).
