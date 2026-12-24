# 01 — Product Baseline (دیتا ریس / Dataris)

## Identity
- **Persian product name:** دیتا ریس (exact canonical spelling across UI, copy, and docs)
- **English product name:** Dataris
- **Category:** Integrated platform for specialized data businesses and long-lived organizational data asset lifecycle management.

## What Dataris Is Not
Dataris is **not** a generic management dashboard, file manager, general project tracker, standalone ETL tool, pure data catalog, or simple customer order portal.

## Core Positioning
Dataris remains meaningful even when an organization has **zero external customers, orders, or client projects**. Long-lived organizational **data assets** are the primary durable capital; projects, customer agreements, and products consume, improve, or produce those assets over time. External customers are one actor in the ecosystem, not the architectural axis.

## Lifecycle Scope
Opportunity discovery → Source research → Data supply planning → Acquisition → Extraction & transformation → Processing → Storage & versioning → Quality validation → Governance & lineage → Requirements & demand matching → Productization → Delivery & acceptance → Ongoing operations & reuse.

## Visual & Engineering Reference
- Approved **Home page** (`apps/web/src/features/status/StatusPage.tsx`) sets the visual baseline: **editorial minimalism with engineering precision**.
- Light theme: warm alabaster (`#f6f6f3` / `#ffffff`); Dark theme: neutral obsidian/graphite (`#111214` / `#17191c`); Accent: disciplined mineral pine/verdigris (`#0f6b56` / `#52b093`).
- Typography: self-hosted `Vazirmatn` for Persian (`letter-spacing: 0`) and clean sans/mono fallback for Latin technical identifiers.
- Geometric identity: deterministic `WorkspaceMark` SVG component.

## Scope Boundary for FP-00 & FP-01
- **In scope:** Complete product architecture documentation (`FP-00`) and integrated, deterministic, isolated frontend simulation environment (`FP-01`) inside existing `apps/web`.
- **Out of scope:** Backend/API/DB/migration/OpenAPI changes, Docker/infra edits, new frontend project, cloud persistence (Firebase/Supabase), FP-02 shell redesign, or building final UIs for all 18 modules.
