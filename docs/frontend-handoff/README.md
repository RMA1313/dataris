# Frontend handoff package

This package describes the current implementation boundary. Start with `AI_STUDIO_CONTEXT.md`, then use `openapi.json` for the HTTP contract. `CAPABILITY_MATRIX.md` records known readiness gates and missing surfaces. Do not treat roadmaps as live API behavior.

## Contract gaps

- OpenAPI exposes status 422 through FastAPI's default `HTTPValidationError`, but runtime handler normalizes it to `{error:{code,message}}`; generated schema therefore does not fully describe runtime validation errors.
- Some workspace, acquisition and operational responses remain untyped (`schema: {}`); quality, identity and catalog identity resolution now expose explicit response models. Open-ended registry metadata remains dictionary-shaped by design.
- The document description says “safe status endpoints” despite containing the full application API.
- Identity login/callback are redirect/cookie flows and do not describe cookie side effects in OpenAPI.
- Requirements, comments, semantic mapping, and complete lineage graph contracts are absent. URL acquisition (501), crawl submission (503), and managed publication dispatch gates block those user journeys.

These are handoff limitations; no schema was invented to conceal them.
