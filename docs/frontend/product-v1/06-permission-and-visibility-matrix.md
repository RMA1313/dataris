# 06 — Permission & Visibility Matrix

> **Security notice:** Access control in `Preview Mode` exists solely to simulate product behavior and validate UX separation. Real multi-tenant security and authorization **must** be enforced server-side in Connected Mode.

## Distinct Authorization Concepts
1. **Identity** — Authenticated user account (`user.id`).
2. **Membership** — Link to organization, workspace, project, or customer org.
3. **Role** — Bundled capabilities (`workspace_admin`, `viewer`, `project_member`, etc.).
4. **Permission** — Atomic action (`project:create`, `project:update`, `project:archive`, `project:associate`, `project:members`, `workspace:members`, `storage:manage`, etc.).
5. **Resource Scope** — Which entities are visible (`org`, `workspace`, `project`, `customer`, `published_only`).
6. **Audience** — `internal` vs `external`.

## Visibility Matrix by Experience Profile

| Domain | E01 Exec | E02 Data Dev | E03 PM | E04 Specialist | E05 Gov/Qual | E06 Admin | E07 Customer |
|---|---|---|---|---|---|---|---|
| Internal Org Inventory | Read all | Read/Plan | Assigned + authorized | Assigned | Read all | Metadata/infra | **Denied** (published products only) |
| Internal Projects | Read all | Read related | Manage assigned | Read/Execute assigned | Quality read | Config read | **Only own linked projects** |
| Internal Costs / Notes | Read | Read dev cost | Project notes | **No cost**; task notes | Quality notes | **No business cost** | **Never visible** |
| Other Customers | Read all | Aggregate only | **None** | **None** | **None** | **None** | **Never visible** |
| Source Atlas | Read | Manage | Read linked | Read/Fetch assigned | Read metadata | Config | **Never visible** |
| Filesystem / Infra Errors | Summary | Summary | Summary | Operational errors | Quality evidence | Full | **Never visible** |
| Deliveries & Acceptances | Read all | Summary | Manage assigned | Prepare | Quality sign-off | Read | **Own customer only** |
| Platform Roles / Storage | Read | Read | **Denied** | **Denied** | **Denied** | Manage | **Denied** |

## External Customer Allowlist Projection
For `audience === 'external'` (E07), Preview selectors construct **new allowlisted objects** containing only approved fields:
- **Projects:** `id`, `name`, `description`, `phaseLabel`, `scheduleStatus`, `acceptanceStatus` (no internal workspace/team/cost/blocker details).
- **Requests:** `id`, `title`, `description`, `operationalStatus`, `resolutionSummary`, `submittedAt`, `updatedAt` (no internal notes or sourcing strategy).
- **Products / Deliveries:** `id`, `name`, `version`, `summary`, `formats`, `publishedAt`, `deliveryStatus`, `acceptanceStatus` (no internal asset lineage, storage paths, or other customers' names).
- **Messages:** Only `audience === 'customer'` threads; `internalNotes` are **never** attached.
- **Direct ID access:** Requesting an unauthorized project, asset, request, or delivery ID returns `403`/`null` without disclosing the entity's name or existence.
