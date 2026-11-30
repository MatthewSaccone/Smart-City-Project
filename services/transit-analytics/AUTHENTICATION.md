# S6 Authentik access

S6 preserves the team's Authentik migration from main `0ed204a`. The older T008
Markdown statement that reads are anonymous predates that migration; the current
shared OpenAPI and executable [shared verifier](../shared/auth.py) require JWTs.
The formerly linked `docs/Authentik-Migration.md` is missing from this main commit.
This note describes the committed code without modifying shared identity setup.

- `GET /`, `/health`, `/ready` remain public.
- All six original business operations and all five discovery additions require a
  trusted RS256 access token with the configured issuer/audience, `exp`, `iat`,
  `iss`, `aud`, `sub`, and the `smart-city` scope.
- Human `user`, `moderator`, `administrator` roles can read. A machine needs the
  `service` role and the exact `s6:read` permission. Mixed machine/human roles are
  rejected. No caller-supplied identity headers or authentication bypass exists.
- Missing, invalid or expired tokens give 401; insufficient role/permission gives 403;
  unavailable signing keys give retryable503. All use S6's error envelope/request ID.

Use the team's provisioned provider, application and accounts. The existing
[scope mapping](../../infrastructure/authentik/smart-city-scope-mapping.txt) maps
`sc-users` to a human user, and `sc-services` plus `sc-s6-read` to a machine reader.
Do not put machine accounts in human role groups. No new identity server is added.

## Native resource-server settings

```powershell
$env:APP_ENV = 'development'
$env:JWT_ISSUER = 'http://localhost:8088/application/o/smart-city/'
$env:JWT_AUDIENCE = 'smart-city-api'
$env:JWT_JWKS_URL = 'http://localhost:8088/application/o/smart-city/jwks/'
```

The issuer must match exactly, including its trailing slash. Root Compose already
passes the team's JWT settings. Its development-only internal JWKS address is
`http://authentik-server:9000/.../jwks/` with `APP_ENV=development` and
`JWT_ALLOW_INSECURE_JWKS=true`. Other remote JWKS endpoints must use HTTPS.

## Dashboard

Start the existing frontend with `FRONTEND_PUBLIC_URL` equal to its browser origin,
normally `http://localhost:3000`, and `TRANSIT_API_URL=http://127.0.0.1:8086`.
Use the existing **Sign in with Authentik** link; its provider callback must match
`http://localhost:3000/api/auth/callback` for that origin.

The S6-owned `/api/transit` handler calls the unchanged shared session helper,
reads the HTTP-only `sc_access` cookie, supports the helper's refresh behavior,
and forwards the bearer token server-side. It rejects other origins, arbitrary
actions/URLs, oversized bodies and invalid fields, with bounded upstream requests
and `no-store` responses. Browser JavaScript never receives the token.

## Machine/Swagger callers

Obtain a token using a team-provisioned service account with an Authentik app
password. The existing `services/shared/service_tokens.py` requests
`grant_type=client_credentials`, `scope=smart-city`, client ID, account username
and app password, then caches the short-lived access token. With credentials set
in the caller terminal (never commit real values):

```powershell
$token = Invoke-RestMethod -Method Post -Uri 'http://localhost:8088/application/o/token/' -Body @{
  grant_type = 'client_credentials'
  client_id = 'smart-city-api'
  username = $env:AUTHENTIK_SERVICE_USERNAME
  password = $env:AUTHENTIK_SERVICE_APP_PASSWORD
  scope = 'smart-city'
}
$env:TRANSIT_ACCESS_TOKEN = $token.access_token
$headers = @{ Authorization = "Bearer $env:TRANSIT_ACCESS_TOKEN" }
Invoke-RestMethod 'http://localhost:8086/v1/transit/stops/search?query=Central' -Headers $headers
```

Swagger's Authorize button accepts that access token. A separate terminal needs
its own `$headers` variable. Provider credentials are never query parameters.

Unit/HTTP/Docker/browser tests use temporary genuine RSA signatures/JWKS and the
same shared role/scope rules. They verify resource-server enforcement and the
real HTTP-only-cookie forwarding path, not a deployed Authentik login/refresh.
The preserved `tools/verify_compose.py` wrapper checks an **already configured**
Authentik deployment and gateway using the team's existing per-service credentials;
it no longer creates the isolated stack described in older verification reports.
