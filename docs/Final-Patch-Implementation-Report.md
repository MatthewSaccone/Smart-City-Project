# Final implementation patch report

**Project:** Smart City Microservices System — Group 10, CS4471A/CS9549A

**Status:** Source patch implemented and locally tested where possible. Not a claim of completed deployment or final system acceptance.

## Repository assessment and implementation decisions

The uploaded repository already had seven service projects, registry instance leases, two PostgreSQL-backed registry APIs, HAProxy, Authentik JWT validation, a Next.js frontend, unified Swagger gateway and prototype scaling scripts. The frontend and Swagger gateway bypassed the registry with fixed domain service addresses. Service registrations used shared Compose DNS names rather than individually routable instance origins. Registry lifecycle events were not persisted or streamed. HAProxy used liveness, rather than storage readiness, for backend selection. The local scaling prototype did not actuate real Compose replicas. S7 is an authenticated starter with no gasoline business API; S2 forecast availability is dependent on a model and data not included in the base deployment.

The patch retains FastAPI, Next.js, existing domain endpoints and business logic, Authentik and shared PostgreSQL. It uses the existing registry contract, adding catalogue search, metadata and event streaming. Individual instance addresses and readiness-gated registration are enabled in the Compose and candidate Kubernetes deployment. The local controller operates real containers through trusted operator commands, not a public Docker API. The GKE candidate uses a readiness-filtered ClusterIP service and a two-replica registry Deployment instead of running Docker-specific HAProxy DNS configuration inside Kubernetes. Only reviewed S1 and diagnostic S7 are enabled for manual scale-out; existing HPA prototypes remain separate. No external dependency was introduced into the application runtime. PyYAML is needed only for the offline manifest validator.

## API and persistence changes

| Operation | Behaviour |
|---|---|
| POST /v1/instances/register | Existing key-protected upsert; endpoint must be a credential-free HTTP origin. |
| POST /v1/instances/{instance_id}/heartbeat | Existing key-protected five-second nominal lease renewal; expired lease must re-register. |
| DELETE /v1/instances/{instance_id} | Existing key-protected removal; repeated DELETE returns original 404 status. |
| GET /v1/services?q=... | Search current healthy logical services; name, description, stable consumer link, count and eligible instance metadata. |
| GET /v1/services/{service_id} | Existing lookup with name and description, returns instance origins and lease metadata; 503 if no eligible instance. |
| GET /v1/events | Durable SSE stream; Last-Event-ID or after cursor, lifecycle IDs/types, reconnect support. |
| GET /health and /ready | Existing endpoints retained; registry readiness tests storage, and HAProxy now checks readiness. |
| GET /api/service-status?q=... | Frontend server-side catalogue search; returns safe consumer-facing links without private instance origins. |
| GET /api/service-events | SSE proxy to registry. |
| POST /api/service-request | Same form contract for existing services; actual registry-based invocation and X-Service-Instance response header. S7 explicitly diagnostic only. |
| /s1/... through /s7/... | Unified Swagger gateway now discovers instances before forwarding; auth forwarding preserved and safe retry limited to GET/HEAD. |

`registry_events` is an additive table in SQLite and PostgreSQL. Startup initializes triggers and indexes without deleting existing data; back up the database before deploying. Instance lifecycle and event writes share one transaction. PostgreSQL uses advisory transaction locks for write ordering; SQL was not executed against a real PostgreSQL server in the editing environment. Existing instance rows are not retroactively backfilled with events. No event-log retention policy is implemented. Logical services are represented by the grouped service ID and instance metadata; there is no separate normalized logical-service table.

## Verification executed

| Suite or check | Result |
|---|---:|
| Registry (SQLite API, event persistence, real HTTP replay) | 17 passed, 8 PostgreSQL tests skipped |
| Shared authentication | 14 passed |
| Unified Swagger gateway | 1 passed |
| Frontend discovery Node tests | 4 passed |
| Scaling prototype tests | 24 passed |
| S1 live traffic | 57 passed |
| S2 traffic predictor | 137 passed |
| S3 construction and incidents | 114 passed, 21 skipped, 1 warning |
| S4 parking | 127 passed on rerun |
| S5 weather | 82 passed |
| S6 transit | 124 passed |
| TypeScript static check | Passed |
| Compose YAML parsing | Passed (18 services plus optional overlay) |
| Kubernetes offline structural validation | Passed (25 resources, 10 deployments) |
| Python compilation | Passed for patched registry/shared source |

**Total: 701 tests passed, 29 skipped across the listed suites, counting each suite once.** The original S4 run had 126 passed and 1 failure because the subprocess did not inherit the temporary psycopg path. The full suite was rerun using a temporary environment with the driver available to child processes and all 127 passed. The supplied archive contained a pure-Python psycopg package; it was used with the host libpq for the isolated test runs, not redistributed. PostgreSQL server, Docker, kubectl, PowerShell and cloud credentials were not available. The live HTTP test ran an actual Uvicorn registry process and shared RegistryClient instances using SQLite, then restarted the registry process and verified SSE replay; it is not a real Docker provisioning test. S3 skipped tests require a database environment. Existing S3 warning concerns a deliberately short test HMAC key in a negative test. Full Next.js build/lint and image builds were not run because dependency/network/tool access was unavailable. Kubernetes validation is structural only, not API-server schema validation. No performance/availability targets are claimed beyond executed tests.

## Remaining acceptance checks

1. Run Docker Compose configuration validation, build all images and verify Authentik and database dependencies. Configure S2 with actual historical data/approved model if forecast is required. S7 business API still needs implementation.
2. Execute `scripts/scaling/provision.ps1 -Action Demo -Service live-traffic` against the local stack; verify both replicas, request distribution, removal, original continuity and protected domain responses. Test expiry following crash and recovery after registry outage.
3. Run PostgreSQL integration tests including cross-replica lifecycle event replay; test HAProxy failover and storage failure. The shared database remains a single point of failure.
4. Validate GKE candidate manifests via server-side dry run, configure real image and identity/database dependencies, then deploy and verify runtime scaling. GKE is not deployed or verified. Optional autoscaling must be tested separately and stateful services reviewed before enabling replicas.
5. Collect annotated screenshots and actual test evidence for the report. Update only the original PR2 diagrams that are inaccurate for the verified architecture; the original PR1/PR2 files are not modified by this source patch.

See [runbook](Final-Patch-Runbook.md) for commands and [architecture](architecture/Publish-Find-Subscribe.md) for updated sequence diagrams, interface responsibilities and known limitations. Do not claim the full assignment is complete until the acceptance checks are executed.

## Files created

- `docker-compose.discovery-demo.yml`
- `docs/Final-Patch-Implementation-Report.md`
- `docs/Final-Patch-Runbook.md`
- `docs/architecture/Dynamic-Provisioning.md`
- `docs/architecture/Publish-Find-Subscribe.md`
- `frontend/src/app/api/service-events/route.ts`
- `frontend/src/lib/discovery.d.mts`
- `frontend/src/lib/discovery.mjs`
- `frontend/tests/discovery.test.mjs`
- `infrastructure/kubernetes/discovery/kustomization.yaml`
- `infrastructure/kubernetes/discovery/platform.yaml`
- `infrastructure/kubernetes/discovery/validate.py`
- `scripts/scaling/provision.ps1`
- `scripts/scaling/registry-failover.ps1`
- `service-registry/tests/test_lifecycle_events.py`
- `service-registry/tests/test_live_subscription.py`

## Files modified

- `.env.example`
- `README.md`
- `api-docs/app/main.py`
- `api-docs/tests/test_gateway.py`
- `docker-compose.yml`
- `docs/architecture/Deployment-Architecture.md`
- `docs/architecture/Scaling-and-Routing-T009.md`
- `docs/architecture/Service-Registry.md`
- `frontend/README.md`
- `frontend/src/app/CityShell.tsx`
- `frontend/src/app/ServiceRequestForm.tsx`
- `frontend/src/app/api/service-request/route.ts`
- `frontend/src/app/api/service-status/route.ts`
- `frontend/src/app/layout.tsx`
- `frontend/src/app/services/[serviceId]/page.tsx`
- `haproxy/haproxy.cfg`
- `service-registry/app/main.py`
- `service-registry/app/models.py`
- `service-registry/app/postgres_repository.py`
- `service-registry/app/repository.py`
- `service-registry/tests/test_postgres_repository.py`
- `services/.dockerignore`
- `services/construction-incidents/Dockerfile`
- `services/gasoline-analytics/Dockerfile`
- `services/live-traffic/Dockerfile`
- `services/parking-analytics/Dockerfile`
- `services/shared/registry_client.py`
- `services/traffic-predictor/Dockerfile`
- `services/transit-analytics/Dockerfile`
- `services/weather-analytics/Dockerfile`


**Follow-up:** The above records the original discovery patch. See `Remaining-Implementation-Report.md` for later S7 implementation, S2 integration and revised scaling restrictions.
