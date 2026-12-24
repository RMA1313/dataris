# 03 — Domain Model & Conceptual Diagrams

The diagrams below express the **Target Product Baseline v1.0** domain model. Current live backend DTOs (`docs/frontend-handoff/openapi.json`) implement a project-scoped subset; gaps are recorded in [13-api-and-domain-gaps.md](./13-api-and-domain-gaps.md).

## 1. Product Context

```mermaid
flowchart LR
  Internal[Internal Organization\nدیتا ریس] --> Inventory[(Authorized Data\nAsset Inventory)]
  Customers[Customer Organizations] --> Demand[Requests & Agreements]
  Publishers[External & Internal\nPublishers] --> Sources[Source Atlas]
  Sources --> Supply[Acquisition & Engineering]
  Demand --> Req[Requirements & Coverage]
  Req -.Reuse Check.-> Inventory
  Req -.Gaps Only.-> Supply
  Supply --> Inventory
  Inventory --> Quality[Quality & Governance]
  Quality --> Products[Data Products & Versions]
  Products --> Deliveries[Deliveries & Acceptance]
  Deliveries --> Customers
```

## 2. Organizational Structure & Memberships

```mermaid
erDiagram
  ORGANIZATION ||--o{ WORKSPACE : contains
  ORGANIZATION ||--o{ TEAM : organizes
  ORGANIZATION ||--o{ USER : employs
  WORKSPACE ||--o{ PROJECT : scopes
  TEAM }o--o{ USER : groups
  USER ||--o{ MEMBERSHIP : holds
  MEMBERSHIP }o--|| ROLE : grants
  ROLE }o--o{ PERMISSION : defines
  USER }o--o{ EXPERIENCE_PROFILE : uses
  CUSTOMER_ORG ||--o{ CUSTOMER_CONTACT : has
  CUSTOMER_CONTACT ||--o{ MEMBERSHIP : holds_external
```

## 3. Data Asset & Version Model

```mermaid
erDiagram
  DATA_ASSET ||--o{ ASSET_VERSION : evolves_into
  ASSET_VERSION ||--o{ DATA_FILE : stores
  DATA_FILE }o--|| STORAGE_LOCATION : resides_at
  ASSET_VERSION ||--o| DATA_SCHEMA : declares
  DATA_SCHEMA ||--o{ DATA_FIELD : contains
  ASSET_VERSION ||--o| DATA_PROFILE : summarizes
  ASSET_VERSION ||--o| METADATA_RECORD : describes
  DATA_ASSET }o--o{ ASSET_RELATIONSHIP : links
  DATASET ||--o{ DATA_ASSET : groups
  PROJECT }o--o{ DATA_ASSET : uses_or_produces
```

## 4. Publishers & Sources

```mermaid
erDiagram
  PUBLISHER ||--o{ SOURCE : publishes
  SOURCE ||--o{ ACCESS_METHOD : exposes
  SOURCE ||--o{ SOURCE_ASSESSMENT : evaluated_by
  SOURCE ||--o{ ACQUISITION_PLAN : planned_in
  ACQUISITION_PLAN ||--o{ ACQUISITION_RUN : executes
  ACQUISITION_RUN }o--o{ ASSET_VERSION : produces
```

## 5. Requirements & Coverage

```mermaid
erDiagram
  REQUEST ||--o{ REQUIREMENT : defines
  DATA_OPPORTUNITY ||--o{ REQUIREMENT : defines
  PROJECT ||--o{ REQUIREMENT : scopes
  REQUIREMENT ||--o{ REQUIREMENT_VERSION : versions
  REQUIREMENT_VERSION ||--o{ INFORMATION_ELEMENT : specifies
  INFORMATION_ELEMENT ||--o{ COVERAGE_MAPPING : mapped_via
  COVERAGE_MAPPING }o--o| ASSET_VERSION : matches
  COVERAGE_MAPPING ||--o{ COVERAGE_EVIDENCE : substantiated_by
  COVERAGE_MAPPING ||--o| DATA_GAP : identifies
  DATA_GAP ||--o{ TASK : triggers_supply
```

## 6. Projects & Activities

```mermaid
erDiagram
  PROJECT ||--o{ PROJECT_PHASE : organizes
  PROJECT_PHASE ||--o{ WORK_PACKAGE : splits_into
  WORK_PACKAGE ||--o{ TASK : contains
  PROJECT ||--o{ MILESTONE : tracks
  PROJECT ||--o{ RISK : records
  PROJECT ||--o{ BLOCKER : escalates
  TASK }o--o{ TASK : depends_on
  TASK }o--o{ USER : assigned_to
  TASK }o--o{ DATA_ASSET : touches
  TASK }o--o{ REQUIREMENT : addresses
```

## 7. Products, Publications & Deliveries

```mermaid
erDiagram
  DATA_PRODUCT ||--o{ PRODUCT_VERSION : versions
  PRODUCT_VERSION }o--o{ ASSET_VERSION : composed_of
  PRODUCT_VERSION ||--o{ PACKAGE : packaged_as
  PACKAGE ||--o{ PUBLICATION : published_via
  PUBLICATION }o--o| CUSTOMER_ORG : authorized_for
  AGREEMENT ||--o{ COMMITMENT : specifies
  COMMITMENT ||--o{ DELIVERY : fulfilled_by
  DELIVERY ||--o{ DELIVERY_ITEM : includes
  DELIVERY_ITEM }o--|| PACKAGE : references
  DELIVERY ||--o{ ACCEPTANCE : evaluated_by
  DELIVERY ||--o{ CUSTOMER_FEEDBACK : receives
```

## 8. Governance & Lineage

```mermaid
erDiagram
  DATA_ELEMENT ||--o{ BUSINESS_TERM : defines
  METADATA_RECORD }o--o{ CLASSIFICATION : tagged_with
  DATA_ASSET ||--o{ STEWARD_ASSIGNMENT : governed_by
  DATA_ASSET ||--o{ QUALITY_EVALUATION : evaluated_by
  QUALITY_EVALUATION }o--|| QUALITY_RULE_SET : applies
  QUALITY_EVALUATION ||--o{ QUALITY_ISSUE : raises
  QUALITY_ISSUE ||--o{ REMEDIATION : fixed_by
  ASSET_VERSION ||--o{ LINEAGE_EDGE : upstream_or_downstream
  SOURCE ||--o{ LINEAGE_EDGE : originates
  PIPELINE_RUN ||--o{ LINEAGE_EDGE : transforms
```

## 9. Preview & Connected Architecture

```mermaid
flowchart TB
  UI[Presentation Layer\nReact Pages & Shared Primitives] --> VM[Use Cases / View Models\nTanStack Query & Hooks]
  VM --> Contracts[Typed Domain Contracts\nOpenAPI Schema + Proposed v1 Contracts]
  Contracts --> Mode{Runtime Mode\nDATARIS_PREVIEW_MODE}
  Mode -- connected --> Http[Shared API Client\nsrc/shared/api/http.ts + CSRF]
  Http --> Backend[(Live Dataris Backend\n/api/v1)]
  Mode -- preview only --> MockPlugin[Vite Dev/Preview Middleware\napps/web/mock-api.ts]
  MockPlugin --> SimEngine[Integrated Simulation Store\nSeed + Scenarios + Commands + Visibility]
  UI -.isPreviewMode only lazy chunk.-> Switcher[PreviewControlPopover\nPersona / Scenario / Reset]
  Switcher -. /api/v1/_preview/* .-> MockPlugin
```

## Separation of Project Dimensions
Project `type`, `phase`, `executionStatus`, `scheduleStatus`, and `acceptanceStatus` are modeled as **five independent fields**, never collapsed into one status enum.
