# Application identity and access

The application uses Authlib 1.9.11's provider-neutral OIDC client with Authorization Code flow and S256 PKCE. The provider's discovery issuer, signed ID token, audience, expiry, state, and nonce are checked by Authlib; Dataris also requires the verified issuer and subject before resolving a user. The authorization server remains responsible for authenticating people. Dataris does not store passwords or provider tokens.

The browser holds an opaque `dataris_session` cookie (`HttpOnly`, `SameSite=Lax`, root path, no `Domain`, and `Secure` on deployed HTTPS). PostgreSQL stores only its SHA-256 digest, CSRF digest, user reference, creation/expiry, and revocation time. The separate readable `dataris_csrf` cookie must match both the session's stored digest and the `X-CSRF-Token` header on state-changing requests. The session expires after eight hours by default; `DATARIS_SESSION_LIFETIME_SECONDS` accepts 300–86400 seconds. The signed Starlette cookie is limited to temporary OIDC state, nonce, PKCE verifier, and the validated local return path; it contains no provider access or ID token. Logout revokes the Dataris session. It does not terminate the provider's SSO session, so the provider may sign the user back in without prompting.

## Configuration

Set `DATARIS_OIDC_ISSUER`, `DATARIS_OIDC_CLIENT_ID`, `DATARIS_OIDC_REDIRECT_URI`, `DATARIS_WEB_ORIGIN`, `DATARIS_SESSION_SECRET`, and the existing `DATARIS_DATABASE_CONFIG`. A confidential OIDC client may also receive `DATARIS_OIDC_CLIENT_SECRET`; the Keycloak demonstration uses a public client that requires S256 PKCE. Use a randomly generated session secret with at least 32 characters and inject it through the deployment secret mechanism.

For the Keycloak demonstration, copy `.env.identity.example` to an ignored environment file, replace the bootstrap admin passwords and session secret, and start the `identity-demo` Compose profile alongside the existing deployment environment file. Do not add credentials to the realm JSON or commit the copied file. Run the API and Vite development server on the host for this loopback setup; a containerized API must use an issuer and provider endpoints reachable from inside its container, with the issuer matching the verified token exactly. The demo callback URI is exactly `http://127.0.0.1:8000/api/v1/auth/callback`, and the web origin is `http://127.0.0.1:5173`; both are loopback-only HTTP settings. Configure those exact values in the provider client and its allowed web origin. The development Keycloak server is not a production deployment profile.

On PowerShell, start Keycloak with the existing Compose environment and the ignored identity file:

```powershell
docker compose --env-file .env --env-file .env.identity --profile identity-demo up -d keycloak
```

In the host API shell, set the exact callback values from the ignored file and the existing database configuration/secret injection:

```powershell
$env:DATARIS_OIDC_ISSUER = 'http://127.0.0.1:9080/realms/dataris'
$env:DATARIS_OIDC_CLIENT_ID = 'dataris-web'
$env:DATARIS_OIDC_REDIRECT_URI = 'http://127.0.0.1:8000/api/v1/auth/callback'
$env:DATARIS_WEB_ORIGIN = 'http://127.0.0.1:5173'
$env:DATARIS_COOKIE_SECURE = 'false'
$env:DATARIS_SESSION_SECRET = '<same generated value as .env.identity>'
$env:DATARIS_DATABASE_CONFIG = '<existing database configuration path>'
$env:DATARIS_APPLICATION_ROOT = (Resolve-Path apps/api).Path
$env:PYTHONPATH = 'apps/api;src'
```

Provide the database password through the secret name referenced by the existing YAML configuration. Apply revision 0013 explicitly with `uv run --locked alembic -c src/dataris/migrations/alembic.ini upgrade head`, then run `uv run --locked --group application uvicorn dataris_api.main:app --host 127.0.0.1 --port 8000`. Run the frontend in another shell with `$env:DATARIS_API_ORIGIN='http://127.0.0.1:8000'; npm run dev -- --host 127.0.0.1`. Startup never migrates.

Deployed operation requires HTTPS for the issuer, callback, and web origin, secure cookies, a confidential client secret where supported, protected secret injection, and the exact externally reachable callback URI registered at the provider. Set `DATARIS_COOKIE_SECURE=true`; insecure cookies are accepted only with a loopback issuer. The API never migrates at startup. Run the explicit Alembic upgrade with `DATARIS_APPLICATION_ROOT` pointing to the separately deployed API package so schema drift includes application-owned tables.

## Current authorization boundary

The immutable external identity key is `(issuer, subject)`; email/name are mutable profile attributes. A first verified sign-in creates an active, unprivileged local account. Operators bootstrap an existing active identity with `dataris-admin --issuer <exact-issuer> --subject <exact-subject>`. The operation records an audit event and grants the persisted `platform_admin` role; no first-user privilege or default account exists. The role currently grants `identity:read`, `authorization:probe`, and `instance:admin` at platform scope. `/api/v1/auth/protected` and the hidden `/_identity/probe` page demonstrate the current deny-by-default authorization boundary.

Assignments can store platform, workspace, project, or resource scope. This slice evaluates only platform-scoped grants. Workspace/project models, memberships, project data APIs, role revocation UI, provider-wide logout, and data operations remain outside this slice and belong to M14-C or later. Provider administration and Dataris grants are separate.
