# 15 — Preview Scenario Catalog

## Eight Connected Business Scenarios (Built Into Base Seed World)

| ID | Scenario | Persian Title | Connected Entities & Verification Proof |
|---|---|---|---|
| **A** | Complete reuse | پاسخ کامل از موجودی | Request (`req-01`) from Customer 1 → matches existing Power Plants asset (`asset-01`) from completed internal project (`proj-02`) → `CoverageEvidence` (full) → `DataProduct` → `Delivery` without creating a new acquisition project |
| **B** | Partial reuse | پاسخ جزئی و رفع شکاف | Request (`req-06`) for industrial centers + operator details → matches Companies DB (`asset-02`) partially → `DataGap` triggers targeted supply tasks only for missing attributes |
| **C** | Internal data development | توسعه داخلی بدون کارفرما | Project `proj-07` (پیکره صوتی فارسی) with no customer → audio sources → acquisition runs → raw assets → quality eval → versions → potential internal product |
| **D** | Stale inventory | موجودی قدیمی | Request (`req-20`) matches structure of existing commodity price asset (`asset-05`) but `freshnessStatus === 'stale'` → resolution is `refresh_stale` |
| **E** | Quality rejection | رد کیفیت و اصلاح | Asset version `ver-q-rej` rejected in quality evaluation → `QualityIssue` → remediation `Task` → revised version → re-evaluation passed |
| **F** | Delivery revision | تحویل و بازبینی مرحله‌ای | Delivery `del-rev-1` partially accepted → `CustomerFeedback` → rework `Task` → Delivery `del-rev-2` awaiting final acceptance |
| **G** | Source structure change | تغییر ساختار منبع | Source `src-drift-01` flagged `schema_changed` → linked via `LineageEdge` to 1 acquisition run, 1 pipeline, 2 downstream assets, and 1 downstream product |
| **H** | Customer isolation | جداسازی دو کارفرما | Shared base asset (`asset-shared-01`) feeds distinct products/deliveries for Customer A and Customer B; neither customer can see the other's name, requests, notes, or deliveries |

## 22 Simulation Scenario Overlays (`apps/web/src/preview/scenarios/index.ts`)

| Scenario Key | Mode | Effect |
|---|---|---|
| `default` | Base | Full populated fictional organization (all exact counts) |
| `new_organization` | Empty overlay | 0 projects, 0 assets, 0 requests |
| `empty_inventory` | Empty overlay | Organization & projects exist, 0 data assets |
| `empty_project` | Overlay | Selected project has 0 tasks & 0 assets |
| `limited_access` | Scope overlay | Switches to single-project member persona |
| `read_only` | Scope overlay | Switches to viewer-only persona (mutations blocked `403`) |
| `customer_a` | Scope overlay | Switches to Customer A representative (`E07`) |
| `customer_b` | Scope overlay | Switches to Customer B representative (`E07`) |
| `partial_coverage` | Focus overlay | Highlights Scenario B (`req-06`) |
| `complete_reuse` | Focus overlay | Highlights Scenario A (`req-01`) |
| `delayed_project` | Focus overlay | Highlights delayed project (`proj-08`) |
| `failed_operation` | State overlay | Exposes failed operation record |
| `stale_dataset` | Focus overlay | Highlights Scenario D (`asset-05`) |
| `quality_rejection` | Focus overlay | Highlights Scenario E |
| `incomplete_metadata` | Focus overlay | Highlights assets with missing governance metadata |
| `delivery_awaiting` | Focus overlay | Highlights delivery awaiting acceptance |
| `partial_acceptance` | Focus overlay | Highlights Scenario F |
| `unavailable_capability` | State overlay | Surfaces gated `501`/`503` capability responses |
| `loading_state` | UI state overlay | Adds brief deterministic latency for testing loading states |
| `recoverable_error` | UI state overlay | Returns transient `503` on non-control API reads |
| `permission_denied` | UI state overlay | Returns `403` error envelope |
| `partial_response` | UI state overlay | Returns partial/degraded evidence envelope |

Switching overlays that discard in-memory edits requires explicit confirmation. Reset restores the exact initial deterministic world.
