# SDK generation

`openapi.json` is exported from `dataris_api.main.create_app()` using the locked `.venv-app` environment and current application settings. To refresh it from the repository root in PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path 'src').Path + ';' + (Resolve-Path 'apps/api').Path
$env:UV_PROJECT_ENVIRONMENT = (Resolve-Path '.venv-app').Path
uv run --locked --no-sync --group test python -c "import json; from dataris_api.main import create_app; from dataris_api.config import ApplicationSettings; print(json.dumps(create_app(ApplicationSettings.from_environment()).openapi(), indent=2, sort_keys=True))" | Set-Content -Encoding utf8 docs/frontend-handoff/openapi.json
```

A sharing/export pipeline may generate a TypeScript client with an already approved OpenAPI Generator or `openapi-typescript` tool. Neither is currently a repository dependency, so generation is intentionally documented rather than installed. Pin the chosen generator externally and record its version/config in the frontend project before relying on generated files. Example command when `openapi-typescript` is already available:

```sh
npx --no-install openapi-typescript docs/frontend-handoff/openapi.json -o src/api/schema.ts
```

First validate JSON and OpenAPI references; generated clients do not replace runtime server validation or API behavior review. Treat operation-specific error shapes and untyped free-form evidence fields as contract limitations.
