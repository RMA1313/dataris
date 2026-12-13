# Application identity and access

The application uses Authlib 1.9.11's provider-neutral OIDC client with Authorization Code flow and S256 PKCE. The provider's discovery issuer, signed ID token, audience, expiry, state, and nonce are checked by Authlib; Dataris also requires the verified issuer and subject before resolving a user. The authorization server remains responsible for authenticating people. Dataris does not store passwords or provider tokens.

The browser holds an opaque `dataris_session` cookie (`HttpOnly`, `SameSite=Lax`, root path, no `Domain`, and `Secure` on deployed HTTPS). PostgreSQL stores only its SHA-256 digest, CSRF digest, user reference, creation/expiry, and revocation time. The separate readable `dataris_csrf` cookie must match both the session's stored digest and the `X-CSRF-Token` header on state-changing requests. The session expires after eight hours by default; `DATARIS_SESSION_LIFETIME_SECONDS` accepts 300–86400 seconds. The signed Starlette cookie is limited to temporary OIDC state, nonce, PKCE verifier, and the validated local return path; it contains no provider access or ID token. Logout revokes the Dataris session. It does not terminate the provider's SSO session, so the provider may sign the user back in without prompting.

## Configuration

Set `DATARIS_OIDC_ISSUER`, `DATARIS_OIDC_CLIENT_ID`, `DATARIS_OIDC_REDIRECT_URI`, `DATARIS_WEB_ORIGIN`, `DATARIS_SESSION_SECRET`, and the existing `DATARIS_DATABASE_CONFIG`. The local Keycloak client is confidential, uses S256 PKCE, and receives `DATARIS_OIDC_CLIENT_SECRET` from ignored local configuration. Use a randomly generated session secret with at least 32 characters and inject it through the deployment secret mechanism.

The canonical local deployment is managed through `deploy/compose.ps1`. Setup preserves the retained PostgreSQL and Airflow volumes, creates the ignored `airflow/.identity/` files once, configures a confidential OIDC client and two persistent local users, resolves the locked Python and Node dependencies, applies the explicit registry migration, and starts the services. Keycloak uses persistent local data in the same `dataris-public-pilot` Compose project. Its loopback HTTP settings are development-only.

```powershell
./deploy/compose.ps1 setup
./deploy/compose.ps1 start
./deploy/compose.ps1 ready
./deploy/compose.ps1 credentials
./deploy/compose.ps1 stop
```

`credentials` displays only the local Keycloak administrator and two test-user credentials. Keep its output private. The full ignored `airflow/.identity/credentials.json` and generated realm file are ACL-restricted to the local owner and administrators; setup never replaces them. If the credential file is lost while the persistent Keycloak volume remains, restore the file from a protected backup before setup so the realm is not replaced. Local users are `local-operator` and `local-member`; the former is the explicit Dataris administrator identity after the operator completes the documented grant below, while the latter starts with no platform permissions.

The browser-facing issuer and registered callback use host loopback URLs. The API obtains discovery metadata and performs token, JWKS, and userinfo requests over the private Compose network; the development adapter keeps the public issuer value aligned with Keycloak's `iss` claim. The internal endpoint override is restricted to the canonical local Keycloak service.

To grant platform administration and existing registry-project association permission after the prepared administrator's first sign-in, run the wrapper's explicit, audited bootstrap action. It resolves the exact Keycloak subject and invokes the existing admin command through the API container:

```powershell
./deploy/compose.ps1 bootstrap-admin
```

Deployed operation requires HTTPS for the issuer, callback, and web origin, secure cookies, a confidential client secret where supported, protected secret injection, and the exact externally reachable callback URI registered at the provider. Set `DATARIS_COOKIE_SECURE=true`; insecure cookies are accepted only with a loopback issuer. The API never migrates at startup. Run the explicit Alembic upgrade with `DATARIS_APPLICATION_ROOT` pointing to the separately deployed API package so schema drift includes application-owned tables.

## Current authorization boundary

The immutable external identity key is `(issuer, subject)`; email/name are mutable profile attributes. A first verified sign-in creates an active, unprivileged local account. Operators bootstrap an existing active identity with `dataris-admin --issuer <exact-issuer> --subject <exact-subject>`. The operation records an audit event and grants the persisted `platform_admin` role; no first-user privilege or default account exists. The role grants platform administration plus registry-project association; workspace/project actions are separately assigned within their scopes. `/api/v1/auth/protected` and the hidden `/_identity/probe` page demonstrate the current deny-by-default authorization boundary.

Assignments can store platform, workspace, project, or resource scope. Provider roles do not grant Dataris permissions automatically; all Dataris grants remain explicit and audited. Provider administration and Dataris grants are separate.
