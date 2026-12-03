# Smart City frontend

Next.js App Router application (TypeScript/React). It provides the dashboard, location selection, service search forms, readable results and Authentik-backed authentication. It is deployed through the root Compose project, not Vercel.

## Run and test

From the repository root (PowerShell):

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend test
npm --prefix .\frontend run build
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real up -d --build frontend
```

Open http://localhost:3000. A standalone `npm run dev` is useful for UI development, but a host-only process on Docker Desktop may not reach private dynamically registered container endpoints. Full service requests should run with Compose networking. See [root setup](../README.md).

| Path | Responsibility |
|---|---|
| `src/app/CityShell.tsx` | Shared navigation, location and session UI |
| `src/app/ServiceRequestForm.tsx` | Service-specific request forms |
| `src/app/ServiceResult.tsx` | Human-readable result rendering |
| `src/app/api/` | Server-side auth, geocoding, registry discovery and proxy endpoints |
| `src/lib/auth.ts`, `auth-flow.mjs` | OAuth PKCE, cookies, flow proxy guards |
| `src/lib/discovery.mjs` | Healthy instance selection, safe retry and bearer forwarding |
| `src/lib/simple-searches.mjs`, `service-results.mjs` | Search choices and presentation rules |
| `tests/` | Node regression tests, including auth and discovery |

Server-side configuration includes `REGISTRY_API_URL`, `AUTHENTIK_PUBLIC_URL`, `AUTHENTIK_INTERNAL_URL`, `AUTHENTIK_CLIENT_ID`, `FRONTEND_PUBLIC_URL` and flow slugs. The root Compose configuration supplies these. Cloud custom authentication requires explicit opt-in and a single HTTPS origin; see [custom authentication](../docs/architecture/Custom-Authentication.md). Do not expose provider secrets or tokens to client-side code. The result presenter must not infer prices, freshness or availability from missing data.
