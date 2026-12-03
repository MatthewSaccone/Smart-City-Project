# Smart City Microservices

CS4471 • Group 10 • Western University

A unified city-services application providing traffic, road incidents, parking, weather, transit and fuel information. Seven independently deployable FastAPI services are discovered at runtime through a shared registry. Next.js provides the user interface; Authentik manages identities and access tokens.

**Start here:** [Documentation index](docs/README.md) · [Real-data setup](docs/REAL-DATA-SETUP.md) · [Authentication](docs/Authentik-Migration.md) · [CI/CD](docs/CI-CD.md)

## Architecture

```mermaid
flowchart TD
    User[User] --> UI[Next.js frontend / server-side consumer]
    User -. authentication .-> Auth[Authentik]
    UI -->|Find eligible instances| RP[HAProxy registry entry point]
    RP --> R1[Registry replica 1]
    RP --> R2[Registry replica 2]
    R1 --> DB[(Registry PostgreSQL)]
    R2 --> DB
    UI -->|Invoke discovered instance| S[Seven domain microservices]
    S -->|Publish / heartbeat / deregister| RP
    S --> Data[(Service-owned data stores)]
    Swagger[API docs gateway] -->|Find| RP
    Swagger -->|Invoke| S
```

Consumers discover logical services and healthy instances, then invoke the chosen instance directly over the Docker network. The registry also publishes lifecycle events for subscriptions. HAProxy routes registry requests to healthy replicas. Domain storage is separate from registry storage; shared PostgreSQL is used where configured, and local SQLite-backed services must not be replicated across hosts without a shared-state design. See [Publish/Find/Subscribe](docs/architecture/Publish-Find-Subscribe.md) and [deployment architecture](docs/architecture/Deployment-Architecture.md).

| Service | What it provides | Local port |
|---|---|---:|
| [S1 Live Traffic](services/live-traffic/README.md) | Current route estimates and location-ingestion analytics | 8081 |
| [S2 Traffic Predictor](services/traffic-predictor/README.md) | Future routing estimates and historical analysis | 8082 |
| [S3 Construction & Incidents](services/construction-incidents/README.md) | Provider incidents, municipal restrictions and community reports | 8083 |
| [S4 Parking](services/parking-analytics/README.md) | Nearby facilities and available regional occupancy | 8084 |
| [S5 Weather](services/weather-analytics/README.md) | Weather forecasts, conditions and air quality | 8085 |
| [S6 Transit](services/transit-analytics/README.md) | Nearby stops and published departures | 8086 |
| [S7 Gasoline](services/gasoline-analytics/README.md) | Station search, delayed prices and community price reports | 8087 |
| [Service Registry](service-registry/README.md) | Registration, discovery, leases and events | 8090 |
| API docs gateway | Discovered service APIs and Swagger | 8091 |
| [Frontend](frontend/README.md) | Dashboard and authentication | 3000 |
| Authentik | OAuth2/OIDC identity provider | 8088 |

The provider-backed operations are distinct from synthetic demos and from historical statistical models. Source coverage, timestamps and missing values matter; see [provider documentation](docs/REAL-DATA-SETUP.md).

## Run locally (Windows PowerShell)

Prerequisites: Docker Desktop with Compose v2; Python 3.12 for service development (match Docker and CI); Node.js 22 for frontend development; Git. Start from the repository root. Do not replace an existing `.env` or regenerate database passwords for initialized volumes.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env: replace required secret placeholders; configure providers as needed.
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real config --quiet
```

Prepare `data/city/` using [the import guide](docs/REAL-DATA-SETUP.md) and configure the provider keys. For a new installation configure the Authentik provider, groups, flow and scope mapping according to [authentication setup](docs/Authentik-Migration.md).

```powershell
docker compose @Real up -d --build
docker compose @Real ps
Start-Process 'http://localhost:3000'
```

For a synthetic demo instead use the base file and `docker-compose.offline-demo.yml`; never combine it with the real-data overlay. See [runbook](docs/Remaining-Implementation-Runbook.md) for additional S2 prerequisites and demo limitations. The base and real-data Compose files are deployment contracts; changes require infrastructure review. Stop services with `docker compose @Real stop`. Never delete volumes unless intentionally resetting data after backups.

## Test and contribute

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend test
npm --prefix .\frontend run build
```

Run Python suites in separate component directories because several services use the top-level `app` package. For example:

```powershell
$Root = (Get-Location).Path
$env:PYTHONPATH = "$Root\services;$Root"
python -m pip install -r services/transit-analytics/requirements.txt 'pytest>=8,<9'
Push-Location services/transit-analytics
try { python -m pytest -q -ra tests } finally { Pop-Location }
```

The [GitHub Actions workflow](.github/workflows/ci.yml) tests all services, shared modules, registry, gateway, scaling policy and frontend. Some integration tests require a database or external infrastructure. Read skips and failures rather than treating a green run as proof of live-provider or browser behavior. Use a feature branch, open a pull request and review before merging to `main`.

## Cloud deployment

The existing deployment targets Google Compute Engine using Docker Compose, Caddy HTTPS and IAP SSH. GitHub Actions uses Workload Identity Federation, and only a successful trusted `main` run with `DEPLOY_ENABLED=true` can deploy. Configuration and datasets are kept on the VM. [CI/CD setup and recovery](docs/CI-CD.md) is the operational source of truth. The repository alone cannot confirm that cloud federation, the latest deployment or browser login works. Do not commit `.env`, identity keys, database backups or imported data.

## Repository layout

| Directory | Contents |
|---|---|
| `frontend/` | Next.js UI and server-side auth/discovery API routes |
| `services/` | Seven independently built services; `services/shared/` contains common Python runtime code |
| `service-registry/` | Registry service, repositories and tests |
| `api-docs/` | Discovered OpenAPI aggregation and request proxy |
| `shared/` | Versioned API contract YAML (not the Python package) |
| `scripts/` | Data import, deployment, authentication and scaling tools |
| `infrastructure/` | Authentik scope mapping, Kubernetes design artifacts |
| `docs/` | Architecture, contracts, operation guides and historical coursework evidence |
| `test-results/` | Historical checked-in verification evidence, not current acceptance proof |

See the [documentation index](docs/README.md) for requirements, architecture, API specifications and evidence.
