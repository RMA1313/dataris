# 10 — Business Workflows

## Core Reuse-Before-Acquisition Flow
```mermaid
flowchart TD
  Req[Incoming Request\nor Internal Opportunity] --> Clarify{Clear?}
  Clarify -- No --> Ask[Clarification / Scope Notes] --> Clarify
  Clarify -- Yes --> Elements[Define Information Elements\n& Acceptance Criteria]
  Elements --> Match[Check Authorized Org Inventory]
  Match --> Result{Supply Resolution}
  Result -- Complete Reuse --> Direct[Package & Deliver from Existing Asset]
  Result -- Partial Reuse --> Gap[Create Data Gaps Only for Missing Parts]
  Result -- Refresh Stale --> Refresh[Schedule Refresh Run on Existing Asset]
  Result -- Transform Existing --> Transform[Create Silver/Gold Recipe Run]
  Result -- New Acquisition --> Supply[Plan Source & Acquisition Run]
  Result -- Infeasible --> Reject[Document Constraint & Close/Defer]
  Gap --> Supply
  Supply --> QC[Quality Evaluation & Remediation]
  Refresh --> QC
  Transform --> QC
  QC -- Pass --> Pub[Publish Product Version]
  QC -- Reject --> Fix[Remediation Task -> New Version -> Re-eval] --> QC
  Pub --> Del[Customer Delivery & Acceptance]
  Del -- Partial/Reject --> Rework[Rework Task -> Next Delivery] --> Del
  Del -- Accepted --> Close[Close Commitment; Asset Remains Active]
```

## Distinct Lifecycle Events
- **Registration** ≠ **Processing** ≠ **Validation** ≠ **Certification** ≠ **Publication** ≠ **Delivery** ≠ **Receipt** ≠ **Acceptance**.
- Recording a request never automatically spawns a new project.
- Internal assets persist beyond project completion.
- Acceptance journeys **J01–J28** are indexed in [17-acceptance-and-verification.md](./17-acceptance-and-verification.md).
