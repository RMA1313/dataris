# Domain model

Identifiers exposed by the API are UUIDs unless the OpenAPI schema says otherwise. Workspaces scope projects; project membership/association scopes registry data. Registry source, dataset and distribution identities are maintained separately from acquired asset instances. API authorization is enforced per request; hidden controls are not security boundaries.

| Entity | Meaning and distinction | Lifecycle / constraints |
|---|---|---|
| Workspace | Membership and administration boundary | Active or archived; contains projects |
| Project | Execution and registry association boundary | Active or archived; requires scoped grants |
| User / role assignment | Verified OIDC identity and explicit Dataris grants | Identity key is issuer + subject; role grant has platform/workspace/project/resource scope |
| Source | Publisher/origin description in registry | Distinct from a concrete dataset or acquired bytes |
| Dataset | Canonical subject of collected data | Associated with projects; versions are represented through assets/evidence, not a single mutable file |
| Distribution | Declared way a dataset is made available (e.g. URL/API/file) | Registry entity distinct from source and actual asset |
| Asset | Preserved acquired object with location, hash/size and provenance | May have discovered schema/profile and processing evidence; location is not the dataset itself |
| Recipe | Versioned transformation/integration configuration | Silver transformation recipes and Gold recipes are distinct API resources |
| Pipeline | Project-scoped ordered/validated execution definition | Revisions and runs are separate; capability depends on configured worker/orchestration |
| Execution / operation | Attempted acquisition, processing, package, or delivery work | Asynchronous operations expose IDs/status/history and some cancellation/retry/recovery actions; statuses vary by operation family |
| Quality evaluation | Results of rules against a subject/asset | Independent evidence with rule outcomes and optional violations |
| Acceptance | Explicit decision for an asset/layer/evaluation context | Separate from execution success and quality score; eligibility and decision endpoints exist |
| Data product | Curated product record with immutable versions | Packaging and publication are separate operations and may be gated |

Constraints: all project APIs require workspace and project identifiers; project access is validated server-side. Preserved inputs are not silently replaced. Storage location and policy govern writes. Quality passing does not authorize publication. Source rights and delivery authorization remain explicit policy concerns.

The API does not expose a universal lifecycle enum for all entities. Use each endpoint's schema and capability response; do not normalize status values across families without a client adapter grounded in the contract.
