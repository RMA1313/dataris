# SDK generation

`openapi.json` is the canonical generated HTTP contract. Export and verify it with the repository script and locked `.venv-app` environment:

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
uv run --locked --no-sync --group test python scripts/api_contract.py export
uv run --locked --no-sync --group test python scripts/api_contract.py check
```

Generate a reproducible TypeScript schema client with the existing frontend toolchain. `openapi-typescript` is pinned to `7.10.1` in the frontend package and lockfiles. Run from `apps/web`:

```sh
npx --no-install openapi-typescript@7.10.1 ../../docs/frontend-handoff/openapi.json -o src/api/schema.ts
```

The contract check rejects stale exports, removed operations/responses, and changed existing response schemas. Responses with stable shapes use named models; truly open-ended runtime records use explicit JSON object schemas with additional properties rather than empty schemas. All 422 responses describe the runtime `{error:{code,message}}` envelope. Auth uses an HttpOnly session plus CSRF cookie/header, and protected resources may return 404 on denied access. Pagination is route-specific: catalog lists return `items,total,limit,offset`; acquisition history returns `items` and caps `limit` at 100. Query parameters and filters are defined per operation in OpenAPI. `src/api/schema.ts` is generated output; regenerate it after exporting OpenAPI and review the diff.
