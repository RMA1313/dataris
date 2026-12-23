# Frontend handoff package

This package describes the current implementation boundary. Start with `AI_STUDIO_CONTEXT.md`, then use `openapi.json` for the HTTP contract. `CAPABILITY_MATRIX.md` records known readiness gates and missing surfaces. Do not treat roadmaps as live API behavior.

## Independent development workflow

Use `main` as the shared integration baseline. Each engineer creates a short-lived task branch from the current `main`, opens a pull request, and keeps changes within the ownership below. Do not create branches or worktrees as part of this handoff. Resolve shared contract or fixture changes together before merging dependent work.

| Backend | Frontend | Shared |
|---|---|---|
| Engine, API, database, migrations, authentication, storage, orchestration, security, and backend tests | React application, design system, navigation, localization, user experience, API integration, and frontend tests | OpenAPI contract, generated TypeScript client, synthetic integration fixtures, and acceptance criteria |

Local setup and canonical service endpoints are in the root README under **Self-hosted application deployment**. On the existing configured host, use `./deploy/compose.ps1 status` and `./deploy/compose.ps1 ready`; use `setup` and `start-retained` only for first setup or when services need starting. The web app is `http://127.0.0.1:8088/`, API is same-origin `/api/v1` (host callback port 8010), Keycloak is `http://127.0.0.1:9080/`, and Airflow is `http://127.0.0.1:8080/`. Keep existing ignored `airflow/.env` and `airflow/.identity` configuration.

For backend work, select `.venv-app` with `UV_PROJECT_ENVIRONMENT`, use locked `uv` commands, and run the focused verifier profile for the changed boundary. For frontend work, run `npm ci` and then `npm run dev`, `npm run typecheck`, `npm test`, or `npm run build` in `apps/web`. Synthetic initialization/acceptance is available through the documented `./deploy/compose.ps1 verify-browser` journey; it creates synthetic catalog/storage verification records, so use the established project and avoid treating those records as business data. Never reset shared databases to prepare a task.

After an API change, export and check the contract with `uv run --locked --no-sync --group test python scripts/api_contract.py export` and `... check`, regenerate `src/api/schema.ts` using the pinned command in `SDK_GENERATION.md`, and review the contract/client diff with the fixture and capability updates. Frontend code must use live responses where available; fixtures are explicit examples for gated or unavailable paths and must not mask failed live requests. Current supported live workflows and explicit gates are listed in `CAPABILITY_MATRIX.md` and `WORKFLOWS.md`.

## Contract gaps

- Every documented 422 response uses the runtime `{error:{code,message}}` envelope. Responses whose runtime domain records remain open-ended use an explicit JSON object schema with additional properties; stable acquisition-history, upload-session, operation, quality, identity and catalog surfaces retain their named response models.
- The document description says “safe status endpoints” despite containing the full application API.
- Identity login/callback are redirect/cookie flows and do not describe cookie side effects in OpenAPI.
- Requirements, comments, semantic mapping, and complete lineage graph contracts are absent. URL acquisition (501), crawl submission (503), and managed publication dispatch gates block those user journeys.

These are handoff limitations; no schema was invented to conceal them.
