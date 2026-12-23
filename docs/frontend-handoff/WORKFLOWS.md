# Supported workflows

## Sign in and select scope
1. Navigate to OIDC login with a validated local `next` path and locale.
2. On callback, load `/auth/me`, `/auth/permissions`, and `/workspaces`.
3. Select a workspace, then list projects and retrieve scoped permissions. On 401 restart sign-in; on 404 show unavailable scope without leaking resource details.

## Register and acquire
1. Select/create project; inspect catalog capability and source/dataset candidates.
2. Register or associate supported source/dataset through catalog routes, then configure project storage and quota if needed.
3. Upload a file directly or create a resumable upload session, send parts, and finalize. Inspect acquisition history and resulting asset.
4. URL submission is 501 and crawl submission is 503. Explain unavailability; do not imply a queued job.

## Inspect and engineer a dataset
1. Search catalog; open dataset and evidence/asset detail.
2. Read asset preview/profile; request profiling if available and authorized. Treat sample/scan limits as partial evidence.
3. Validate and preview a Silver or Gold recipe against selected assets; save a versioned recipe.
4. Submit supported Bronze/Silver/Gold or pipeline run, retain returned operation/run ID, and poll detail/history. Use server `available_actions` or endpoint capability before cancellation/retry/recovery.
5. On failure show safe failure code/message, request ID, and eligible recovery actions. Retrying creates/advances an attempt according to operation family; don't submit blindly after timeout.
6. For recorded lineage, request the project-scoped lineage route with a node kind and ID plus `direction=upstream|downstream` and bounded `limit`. Render returned nodes/edges and provenance evidence only; `truncated=true` means traversal stopped at the node limit, while omitted edges mean no relationship was recorded.

## Quality and acceptance
1. Configure rules/rule set; validate and assign it to applicable dataset/layer.
2. Request evaluation; inspect evaluation and rule results/violations, comparisons or schema drift.
3. Check acceptance eligibility and present the explicit decision. Quality pass and operation success are prerequisites/evidence, not automatic acceptance.

## Product and delivery
1. Check product capability; create product and immutable version referencing asset and acceptance evidence.
2. Submit package operation and poll package/operation state.
3. Check publication capability and authorization before publication request. Managed publication submission/dispatch remains gated in current operational acceptance; report that state instead of claiming delivery. Retrieve only when authorized.

## Storage and administration
Workspace/project members, roles, registered roots, location policies, quota, transfer and recovery have dedicated endpoints. Require confirmation for destructive archive/role/policy actions and rely on server errors for final authorization. No generic comments/approval workflow exists.

Storage records include a `capabilities` object. `verification` distinguishes tested local semantics (`local_semantics`), runtime verified endpoint behavior (`runtime_verified`), and provider-dependent S3 semantics (`provider_unverified`). Do not infer conditional creation, atomic rename, consistent listing, or resumable transfer from S3 compatibility alone. Unsupported backend operations use the structured `unsupported_operation` error code; transport and endpoint failures remain operational errors. Each storage ID has its own endpoint, credentials references, and network configuration.
# Data requirements and coverage

Project members with update permission create versioned requirements with stable identifiers, acceptance criteria, and structured information needs. Requirement datasets are explicitly mapped to datasets already associated with that project. Reviewers record complete, partial, missing, or unknown coverage with evidence references and a decision; no review means unknown. Updates retain project isolation and writes use the session CSRF token. Candidate source discovery and approval are a separate workflow tracked by DTR-117.
