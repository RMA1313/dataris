# Frontend handoff package

This package describes the current implementation boundary. Start with `AI_STUDIO_CONTEXT.md`, then use `openapi.json` for the HTTP contract. `CAPABILITY_MATRIX.md` records known readiness gates and missing surfaces. Do not treat roadmaps as live API behavior.

## Independent development workflow

Use `main` as the shared integration baseline. Each engineer creates a short-lived task branch from the current `main`, opens a pull request, and keeps changes within the ownership below. Do not create branches or worktrees as part of this handoff. Resolve shared contract or fixture changes together before merging dependent work.

| Backend | Frontend | Shared |
|---|---|---|
| Engine, API, database, migrations, authentication, storage, orchestration, security, and backend tests | React application, design system, navigation, localization, user experience, API integration, and frontend tests | OpenAPI contract, generated TypeScript client, synthetic integration fixtures, and acceptance criteria |

Local setup and canonical service endpoints are in the root README under **Self-hosted application deployment**. On the existing configured host, use `./deploy/compose.ps1 status` and `./deploy/compose.ps1 ready`; use `setup` and `start-retained` only for first setup or when services need starting. The web app is `http://127.0.0.1:8088/`, API is same-origin `/api/v1` (host callback port 8010), Keycloak is `http://127.0.0.1:9080/`, and Airflow is `http://127.0.0.1:8080/`. Keep existing ignored `airflow/.env` and `airflow/.identity` configuration.

For backend work, select `.venv-app` with `UV_PROJECT_ENVIRONMENT`, use locked `uv` commands, and run the focused verifier profile for the changed boundary. For frontend work, run `npm ci` and then `npm run dev`, `npm run typecheck`, `npm test`, or `npm run build` in `apps/web`. Synthetic initialization/acceptance is available through the documented `./deploy/compose.ps1 verify-browser` journey; it creates synthetic catalog/storage verification records, so use the established project and avoid treating those records as business data. Never reset shared databases to prepare a task.

### Frontend runtime modes (Preview vs Connected)

- **Connected mode (default in `apps/web`):** `npm run dev` (or `npm run dev:connected` at the repo root) proxies `/api` to `DATARIS_API_ORIGIN` (defaulting to `http://127.0.0.1:8000` in dev only). `npm run preview` uses `DATARIS_API_ORIGIN` when set or relies on same-origin routing when unset. It **never** falls back to synthetic fixtures.
- **Preview mode (explicit opt-in):** `npm run dev:preview` (or `DATARIS_PREVIEW_MODE=true`) mounts isolated synthetic fixtures from `apps/web/mock-api.ts` and displays a restrained **Preview / پیش‌نمایش** indicator (`Sample data. Operations are simulated.`). The root workspace `npm run dev` script uses `dev:preview` so Google AI Studio can render the frontend without a live backend.
- **Configuration guards:** `DATARIS_PREVIEW_MODE=true` is rejected during `vite build` and when combined with `DATARIS_API_ORIGIN`. Invalid `DATARIS_PREVIEW_MODE` values or non-HTTP(S) `DATARIS_API_ORIGIN` URLs fail startup. Production Docker/nginx builds (`apps/web/Dockerfile`) never include `mock-api.ts`.
- **Verification baseline (WP-02 / FE-004–FE-009, WP-03 + WP-04 / FE-010–FE-018, WP-05 + WP-06 / FE-019–FE-035):** All CSRF cookie reads are consolidated in `apps/web/src/shared/api/http.ts` (`getCsrfToken()`), shared runtime envelope guards (`isItemsEnvelope`, `isPaginatedEnvelope`, `isTotalPaginatedEnvelope`) and OpenAPI schema types (`src/api/schema.ts`) are integrated across feature API clients, external/internal URLs are validated by `shared/security/url.ts`, destructive actions use the accessible `ConfirmDialog` (`shared/ui/ConfirmDialog.tsx`), inline UI copy is centralized in `src/shared/i18n.ts` with EN/FA parity, route pages are lazy-loaded via `React.lazy` with `RouteErrorBoundary`, and branding PNGs are resized (`icon.png` 400 KB → 11 KB, `logo.png` 447 KB → 53 KB). WP-03/04 implemented the dual-theme token system (`apps/web/src/styles.css`, 79 defined tokens, 0 missing), readable typography scale, anti-slop cleanup, refined `AppShell` navigation, and aligned reference product pages. WP-05/06 implemented Quality & Acceptance (`QualityPage`), Pipelines & Runs (`PipelinesPage`), Data Products, Versions, Packages & Publications (`ProductsPage`), minimal platform role administration (`AdminPage`), wired the previously unrouted `SchedulesPage`, promoted `Pipelines`, `Products`, `Data quality`, `Schedules`, and `Administration` into `AppShell` and `ProjectPage` navigation, and added contract-aligned synthetic preview fixtures (keeping execution/role grants honestly gated at `501`). `npm run typecheck`, `npm run lint`, `npm run test` (61/61 tests across 17 files), and `npm run build` pass in `apps/web`. See `docs/frontend/wp-02-completion-report.md`, `docs/frontend/wp-03-wp-04-completion-report.md`, and `docs/frontend/wp-05-wp-06-completion-report.md` for full evidence and unverified boundaries.

After an API change, export and check the contract with `uv run --locked --no-sync --group test python scripts/api_contract.py export` and `... check`, regenerate `src/api/schema.ts` using the pinned command in `SDK_GENERATION.md`, and review the contract/client diff with the fixture and capability updates. Frontend code must use live responses where available; fixtures are explicit examples for gated or unavailable paths and must not mask failed live requests. Current supported live workflows and explicit gates are listed in `CAPABILITY_MATRIX.md` and `WORKFLOWS.md`.

## Contract gaps

- Every documented 422 response uses the runtime `{error:{code,message}}` envelope. Responses whose runtime domain records remain open-ended use an explicit JSON object schema with additional properties; stable acquisition-history, upload-session, operation, quality, identity and catalog surfaces retain their named response models.
- The document description says “safe status endpoints” despite containing the full application API.
- Identity login/callback are redirect/cookie flows and do not describe cookie side effects in OpenAPI.
- Requirements, comments, semantic mapping, and complete lineage graph contracts are absent. URL acquisition (501), crawl submission (503), and managed publication dispatch gates block those user journeys.

These are handoff limitations; no schema was invented to conceal them.

## Bilingual domain terminology glossary (EN / FA)

Use these canonical terms consistently across UI copy, labels, and documentation:

| English | Persian (فارسی) | Notes |
|---|---|---|
| Workspace | فضای کاری | Top-level tenant/team boundary |
| Project | پروژه | Scoped unit containing catalog, storage, and operations |
| Dataset | مجموعه‌داده | Canonical dataset record |
| Data asset | دارایی داده / دارایی | Registered physical/logical data file or output |
| Data source | منبع داده / منبع | Registered external or internal origin |
| Acquisition | دریافت داده | Upload, URL, API, or crawl ingestion workflow |
| Transformation | تبدیل | Silver/semantic transformation recipe or step |
| Pipeline | خط پردازش | Orchestrated processing pipeline (Airflow-backed) |
| Operation | عملیات | Tracked asynchronous execution record |
| Storage | ذخیره‌سازی | Permitted roots, destinations, quotas, and transfers |
| Data quality | کیفیت داده | Quality rules, evaluations, and evidence |
| Lineage | دودمان داده | Input/output relationships across assets and runs |
| Provenance | منشأ | Source origin, checksum, and execution metadata |
| Permission | مجوز | Role-based access capability |
| Preview | پیش‌نمایش | Synthetic preview mode or bounded data sample |
