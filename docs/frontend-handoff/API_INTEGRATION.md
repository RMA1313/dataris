# API integration

## Base and version
Use same-origin `/api/v1` in the retained deployment (Vite proxies `/api`); local API defaults to `http://127.0.0.1:8000`. Version is in OpenAPI `info.version`; URL prefix `/api/v1` is the current API namespace. The exact contract is `openapi.json`.

## Authentication and CSRF
OIDC Authorization Code + S256 PKCE: navigate to `GET /api/v1/auth/login?next=...&locale=en|fa`; callback sets an HttpOnly `dataris_session` and readable `dataris_csrf` cookie, then redirects to web callback. `GET /auth/me` and `/auth/permissions` establish current identity/grants. Browser requests use credentials. Every state-changing authenticated request must send `X-CSRF-Token` equal to the `dataris_csrf` cookie. Logout revokes server session and clears cookies. Default lifetime is eight hours; expiration/revocation returns 401. OIDC provider owns sign-in, Dataris stores no password/provider token.

## Authorization and errors
Server authorization is authoritative. Project APIs take workspace and project UUIDs and verify membership/association on each request. Permission-denied/missing protected resources can intentionally appear as 404. Common errors are `{ "error": { "code": "...", "message": "..." } }` for HTTP exceptions, validation (`422 invalid_request`), internal (`500 internal_error`), and not found; `X-Request-ID` is returned for support correlation. Do not rely on undocumented detail text.

## Lists, files and operations
Some list APIs use `limit`/`offset`; others have route-specific filters. Search response explicitly includes `items,total,limit,offset`. Do not assume universal pagination, sorting or filter semantics. Upload endpoint is multipart (`dataset_id`, optional `source_id`, `description`, `file`); resumable upload sessions expose create/read/chunk/finalize/cancel. Download/content access is permission checked; use preview endpoints for bounded samples.

202 operation responses yield an operation/run identifier. Poll corresponding detail/list/history endpoint; terminal states and action availability vary. Cancel, retry, recover and reconcile exist only on selected operation families. No universal push progress stream or retry policy is specified; do not invent one. Preserve operation IDs and display server state. Avoid duplicate submission on ambiguous network outcomes.

## Gates
Check each `capabilities` endpoint before enabling relevant feature controls. URL acquisition is explicitly 501; crawl submission is 503. Product publication and some dispatch paths have operational gates. A 503 may also mean transient dependency/dispatch unavailability, so show the response and existing operation identity where returned.
