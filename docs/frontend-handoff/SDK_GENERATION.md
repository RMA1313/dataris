# SDK generation

`openapi.json` is the canonical generated HTTP contract. Export and verify it with the repository script and locked `.venv-app` environment:

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
uv run --locked --no-sync --group test python scripts/api_contract.py export
uv run --locked --no-sync --group test python scripts/api_contract.py check
```

Generate a reproducible TypeScript schema client with the existing frontend toolchain. Pin `openapi-typescript` to `7.10.1` in the frontend project lockfile, then run:

```sh
npx --no-install openapi-typescript@7.10.1 docs/frontend-handoff/openapi.json -o src/api/schema.ts
```

The contract check rejects stale exports, removed operations/responses, and changed existing response schemas. New response models make the selected catalog, acquisition, and operation contracts explicit; remaining dictionary payloads and operation-specific error bodies remain represented as generated JSON schemas and need follow-up typed models where frontend use demonstrates value. Authentication uses HttpOnly session plus CSRF cookie/header; protected resources may return 404 on denied access. List pagination is route-specific: catalog entity lists return `items,total,limit,offset`, catalog search uses the same envelope, while acquisition history currently returns `items` and caps `limit` at 100. Query parameters and filters are defined per operation in OpenAPI.
