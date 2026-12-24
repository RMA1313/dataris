# 11 — Measurement Semantics (7 Independent Measures)

Dataris **never** collapses project or asset health into a single arbitrary percentage. Every measure is calculated independently from real seed/domain evidence and returns **`unavailable`** (never `0%` or `100%`) when required evidence is absent.

| # | Measure | Formula / Rule | Denominator / Basis | Missing Evidence Rule |
|---|---|---|---|---|
| 1 | **Execution Progress** | `sum(weight of completed tasks) / sum(weight of active non-cancelled tasks)` | Non-cancelled project tasks with numeric weight > 0 | Returns `unavailable` when active task count or total weight is `0` |
| 2 | **Requirements Coverage** | Count breakdown (`full`, `partial`, `missing`, `unreviewed`) — **partial is never hardcoded to 50%** | Information elements linked to requirement/project | Returns `unavailable` when `totalElements === 0` or none reviewed |
| 3 | **Delivery Readiness** | `ready or delivered items with passed criteria / total commitment items` | Commitment `deliveryItems` | Returns `unavailable` when no delivery items exist |
| 4 | **Customer Acceptance** | Latest recorded customer acceptance decision (`accepted`, `partial`, `rejected`, `awaiting`) | Formal `Acceptance` records per delivery | Returns `unavailable` when no delivery has occurred |
| 5 | **Schedule Status** | Derived from simulation clock vs milestone/task due dates (`on_track`, `at_risk`, `delayed`, `completed`) | Active milestones & tasks with due dates | Returns `unavailable` when no due dates are recorded |
| 6 | **Data Freshness** | Age (`simNow - latestVersion.producedAt`) vs asset `expectedCadenceDays` (`fresh`, `aging`, `stale`) | Latest non-archived `AssetVersion` | Returns `unavailable` when cadence or version timestamp is missing |
| 7 | **Data Quality** | Latest `QualityEvaluation` outcome for the **specific asset version** (`passed`, `warning`, `failed`) | Version-matched `QualityEvaluation` records | Returns `unavailable` when that exact version has no evaluation |

All selectors live in `apps/web/src/preview/selectors/index.ts` and are unit-tested with fixed simulation clock (`2026-12-20T09:00:00Z`).
