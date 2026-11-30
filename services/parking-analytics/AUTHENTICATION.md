# S4 authentication after the team's Authentik migration

S4 uses the existing [shared verifier](../shared/auth.py) from main commit
`0ed204a`. This refinement does not change shared authentication or issue tokens.
The previously linked `docs/Authentik-Migration.md` is absent from that commit;
this S4-owned note documents the behavior actually present in the code.

## Access rules

- `GET /`, `/health`, `/ready` are public.
- All parking business endpoints, including the new `/locations` and `/nearby`,
  require an RS256 access JWT from the configured issuer, audience and trusted
  JWKS, with `exp`, `iat`, `iss`, `aud`, `sub`, and the `smart-city` scope.
- Human `user`, `moderator`, or `administrator` roles can read parking information.
  A machine needs the `service` role and `s4:read` permission for these GETs.
- `POST /v1/parking/occupancy/estimate` needs a machine `service` identity and
  `parking:estimate`. A human administrator is not an estimator identity.
  Mixing machine and human roles is rejected.
- Missing/invalid/expired credentials give 401; verified identities without the
  required role/permission give 403; unavailable trusted signing keys give 503.

Administrators control group membership. The committed
[Authentik scope mapping](../../infrastructure/authentik/smart-city-scope-mapping.txt)
maps `sc-users` to a human user, `sc-services` plus `sc-s4-read` to a machine
reader, and `sc-parking-estimate` to the estimator permission. Bind this mapping
to the provider's `smart-city` scope. Do not give service accounts human groups.
The team must provision the OAuth provider, application and accounts in Authentik;
this service does not bootstrap a shared identity deployment.

## Local resource-server configuration

Use the team's settings from [`.env.example`](../../.env.example). For native S4:

```powershell
$env:JWT_ISSUER = 'http://localhost:8088/application/o/smart-city/'
$env:JWT_AUDIENCE = 'smart-city-api'
$env:JWT_JWKS_URL = 'http://localhost:8088/application/o/smart-city/jwks/'
```

The issuer must exactly match the issued token, including its trailing slash.
Compose uses internal `http://authentik-server:9000/.../jwks/` with the existing
`APP_ENV=development` and `JWT_ALLOW_INSECURE_JWKS=true`. Outside explicit local
development the shared verifier requires HTTPS. No authentication bypass exists.

## Dashboard sign-in

Run the frontend with `FRONTEND_PUBLIC_URL` matching its browser origin and
`PARKING_API_URL` pointing to S4 (default `http://localhost:8084`). The team must
configure the existing Authentik application's callback to
`http://localhost:3000/api/auth/callback` for this default origin. Use the existing
**Sign in with Authentik** link. The S4 page sends same-origin requests to its
own Next handler, which reads the existing HTTP-only `sc_access` cookie via
`frontend/src/lib/auth.ts`, supports that helper's refresh behavior, and forwards
`Authorization: Bearer <access-token>` server-side. Users do not enter tokens in
the parking form. The handler does not expose tokens to browser JavaScript.

## CLI / machine callers

Use a team-provisioned Authentik service account and its app password with
`services/shared/service_tokens.py`. The existing implementation requests
`grant_type=client_credentials`, `scope=smart-city`, the client ID, account
username and app password; it caches the short-lived returned access token.
For a PowerShell demonstration after setting these environment variables in the
caller terminal (never commit real values):

```powershell
$env:APP_ENV = 'development'
$env:AUTHENTIK_TOKEN_URL = 'http://localhost:8088/application/o/token/'
# AUTHENTIK_SERVICE_USERNAME and AUTHENTIK_SERVICE_APP_PASSWORD must be provisioned.
$tokenResponse = Invoke-RestMethod -Method Post -Uri $env:AUTHENTIK_TOKEN_URL -Body @{
  grant_type = 'client_credentials'
  client_id = 'smart-city-api'
  username = $env:AUTHENTIK_SERVICE_USERNAME
  password = $env:AUTHENTIK_SERVICE_APP_PASSWORD
  scope = 'smart-city'
}
$env:PARKING_ACCESS_TOKEN = $tokenResponse.access_token
$headers = @{ Authorization = "Bearer $env:PARKING_ACCESS_TOKEN" }
Invoke-RestMethod 'http://localhost:8084/v1/parking/ingestion/status' -Headers $headers
```

The new backend/browser verification uses temporary genuine RSA/JWKS identities
with the same shared access rules. It verifies signed-token enforcement and
cookie forwarding, **not** Authentik OAuth login, account provisioning or refresh
against a running identity provider. Those require the team's configured stack.
The existing `tools/verify_compose.py` / `verify_s4_integration.py` wrappers now
check an already configured Authentik deployment and gateway; historical reports
from before the migration are not evidence of today's identity deployment.
