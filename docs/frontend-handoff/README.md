# Frontend handoff package

This package describes the current implementation boundary. Start with `AI_STUDIO_CONTEXT.md`, then use `openapi.json` for the HTTP contract. `CAPABILITY_MATRIX.md` records known readiness gates and missing surfaces. Do not treat roadmaps as live API behavior.

## Contract gaps

- Every documented 422 response uses the runtime `{error:{code,message}}` envelope. Responses whose runtime domain records remain open-ended use an explicit JSON object schema with additional properties; stable acquisition-history, upload-session, operation, quality, identity and catalog surfaces retain their named response models.
- The document description says “safe status endpoints” despite containing the full application API.
- Identity login/callback are redirect/cookie flows and do not describe cookie side effects in OpenAPI.
- Requirements, comments, semantic mapping, and complete lineage graph contracts are absent. URL acquisition (501), crawl submission (503), and managed publication dispatch gates block those user journeys.

These are handoff limitations; no schema was invented to conceal them.
