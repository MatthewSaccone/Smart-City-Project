# Smart City Microservices

**CS4471 — Group 10 — Western University**

Smart City Microservices is a unified city-services application providing traffic, road incident, parking, weather, transit and fuel information. Seven independently deployable FastAPI microservices are discovered at runtime through a service registry. A Next.js frontend provides a unified interface, and Authentik manages user identities and access to protected services.

## 1. Run the application on the cloud

**Live application: [https://smart-city.34-130-251-79.sslip.io/](https://smart-city.34-130-251-79.sslip.io/)**

The application is hosted on a Google Cloud Compute Engine virtual machine in the Toronto region. No installation, Docker environment, Google Cloud account or external API credentials are required for an end user accessing the existing deployment.

1. Open the application URL in a modern web browser.
2. Sign in with an authorized Smart City account. Use the sign-up option if enrollment has been enabled, or request a demonstration account from the project team.
3. Select a microservice from the dashboard.
4. Enter a location, route or other requested inputs and submit the search.
5. Review the returned information, including source and observation timestamps where available. Sign out when finished.

Demonstration account credentials are supplied separately through an authorized channel, not stored in this repository. The URL requires the existing VM, identity provider and application containers to remain operational. If cloud access is unavailable, the local execution procedure below is an alternative.

## 2. System artefacts and requirements

### 2.1 Submitted artefacts

| Artefact | Location / execution method |
|---|---|
| System source code | [GitHub repository](https://github.com/MatthewSaccone/Smart-City-Project) and submitted source archive |
| Runnable system | `docker-compose.yml`, Compose overlays and component Dockerfiles; build and start using the instructions in Section 3 |
| Hosted executable application | Public HTTPS URL in Section 1 |
| Configuration template | [`.env.example`](.env.example) |
| Automated tests | Component `tests/` directories, frontend tests and [GitHub Actions workflow](.github/workflows/ci.yml) |
| Supporting information | [Documentation index](docs/README.md), architecture, requirements, API contracts and test evidence |

The application is a containerized web system, not a standalone Windows `.exe`. Docker Compose builds runnable container images from the supplied source and starts the application, its identity provider, databases and supporting services. The public deployment is another way to execute the system. Production credentials, private database contents, downloaded datasets and cloud-only configuration are not included in the source archive. Prebuilt application images are not included in the source archive; if required as a separate submission artefact, they must be exported separately.

### 2.2 Hardware requirements

| Resource | Recommended local hosting configuration | Existing cloud VM configuration |
|---|---|---|
| Processor | 4 CPU cores, x86-64 | 4 vCPUs (`e2-standard-4`) |
| Memory | 16 GB RAM | 16 GB RAM |
| Storage | At least 40 GB available for images, builds and datasets | 80 GB balanced persistent disk |
| Operating system | Windows with WSL 2 and Docker Desktop, or compatible Linux | Ubuntu 24.04 LTS |
| Network | Internet access for initial image builds, imports and provider-backed operations | Internet access; public HTTPS through Caddy |

Local figures are recommended planning specifications, not experimentally determined minimum requirements. Actual requirements depend on the number of running containers, build cache and imported datasets. A browser-only user needs a supported device with a modern web browser and internet access, not the hosting hardware above.

### 2.3 Software requirements for local execution

- Docker Desktop with Linux containers and WSL 2 enabled on Windows, or Docker Engine on Linux; Docker Compose v2.
- Git, if obtaining the source from GitHub rather than the submission archive.
- Python 3.12 for dataset preparation, development and backend testing. The containerized backend supplies its own Python runtime.
- Node.js 22 and npm only for frontend development and running frontend tests outside Docker; the frontend image supplies its own runtime.
- A modern web browser (e.g., Chrome, Edge or Firefox).
- Provider credentials for full real-data functionality (see Section 3.4).

All local commands below use Windows PowerShell and are run from the repository root. Docker Desktop must be running. The equivalent Docker Compose commands also work on Linux, but PowerShell-specific commands and scripts need appropriate adaptation.

## 3. Run the application locally

### 3.1 Obtain the source

Clone the repository (requires access to the GitHub repository):

```powershell
git clone https://github.com/MatthewSaccone/Smart-City-Project.git Smart-City-Microservices
cd Smart-City-Microservices
```

Alternatively, extract the submitted source archive and open PowerShell in the extracted directory containing `docker-compose.yml`. Do not clone again if you already have the repository.

Verify Docker and the development tools you intend to use:

```powershell
docker --version
docker compose version
py -3.12 --version
```

### 3.2 Configure the environment

Create a local `.env` only if one does not already exist:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Replace the secret placeholders in `.env.example` with unique, strong, randomly generated values (URL-safe characters are recommended for database passwords). Required settings include `REGISTRY_API_KEY`, `POSTGRES_PASSWORD`, `TRAFFIC_POSTGRES_PASSWORD`, `INCIDENTS_POSTGRES_PASSWORD`, `AUTHENTIK_DB_PASSWORD` and `AUTHENTIK_SECRET_KEY`. Configure additional passwords if using optional database overlays. Retain the local identity settings below:

| Variable | Local value |
|---|---|
| `APP_ENV` | `development` |
| `FRONTEND_PUBLIC_URL` | `http://localhost:3000` |
| `AUTHENTIK_PUBLIC_URL` | `http://localhost:8088` |
| `AUTHENTIK_CLIENT_ID` / `JWT_AUDIENCE` | `smart-city-api` |
| `JWT_ISSUER` | `http://localhost:8088/application/o/smart-city/` |
| `JWT_JWKS_URL` | `http://authentik-server:9000/application/o/smart-city/jwks/` |
| `JWT_ALLOW_INSECURE_JWKS` | `true` (local development only) |

Never reuse the cloud `.env` for a local installation. Never commit actual credentials or regenerate database passwords for already initialized volumes. Do not print the expanded Compose configuration because it can contain secrets.

Select and validate the real-data configuration:

```powershell
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real config --quiet
```

If the validation produces an error, resolve it before proceeding. In a new PowerShell session, define `$Real` again before using it.

### 3.3 Initialize Authentik (first installation only)

Start the identity provider and its database:

```powershell
docker compose @Real up -d authentik-server authentik-worker
docker compose @Real ps
```

Once Authentik is healthy, open [initial administrator setup](http://localhost:8088/if/flow/initial-setup/) and establish the local administrator account. For an existing installation, use [the administration interface](http://localhost:8088/if/admin/) and the existing administrator instead. See [Authentik's initial setup documentation](https://docs.goauthentik.io/install-config/install/docker-compose/).

In the Authentik administration interface, configure the application and OAuth2/OpenID provider using [Authentik setup and verification](docs/Authentik-Migration.md):

| Provider setting | Required local configuration |
|---|---|
| Application slug | `smart-city` |
| Client type / ID | Public / `smart-city-api` |
| Grant types | Authorization Code (PKCE) and Refresh Token |
| Signing key | Selected signing certificate for RS256 |
| Redirect URI | Strict authorization: `http://localhost:3000/api/auth/callback` |
| Swagger redirect URI (if used) | Strict authorization: `http://localhost:8091/docs/oauth2-redirect` |
| Scopes | `openid`, `smart-city`, `offline_access` (and approved additional scopes as needed) |
| Authorization flow | Approved provider authorization flow; first-party implicit consent may be used if permitted, not the OAuth implicit grant |

Create the `smart-city` scope mapping using [the supplied expression](infrastructure/authentik/smart-city-scope-mapping.txt), attach it to the provider, and configure the required groups and policy bindings. Create an authorized standard user in `sc-users`; do not give demonstration users administrator privileges. For custom registration, configure the enrollment flow as described in [custom authentication](docs/architecture/Custom-Authentication.md). Do not enable unrestricted enrollment without reviewing its security settings.

Confirm that the issuer is correct:

```powershell
Invoke-RestMethod 'http://localhost:8088/application/o/smart-city/.well-known/openid-configuration' |
    Select-Object issuer, authorization_endpoint, token_endpoint, jwks_uri
```

Keep `localhost` consistent for browser access to both the frontend and Authentik. A new local installation needs its own provider and user configuration; the production authentication database is not part of the submission.

### 3.4 Configure providers and prepare datasets

For full real-data operation, supply authorized API keys in the private `.env`:

| Credential | Used by |
|---|---|
| `TOMTOM_API_KEY` | Traffic routing, future route estimates, incident and nearby POI searches |
| `TRANSITLAND_API_KEY` | External transit stop and departure queries |
| `OIL_API_KEY` | External fuel price lookup |
| `OIL_API_DAILY_LIMIT=45` | Application-side daily fuel-price request cap; lower if needed |

Open-Meteo and the documented public regional feeds do not need these keys. Provider plans, limits and geographic coverage vary. Missing credentials or observations can prevent particular operations from returning results; do not treat missing data as zero or a synthetic result as live data. External services may have usage limits or charges; configure provider-side spending and quota controls before making requests.

Prepare the local Toronto datasets:

```powershell
py -3.12 -m venv .venv-data
.\.venv-data\Scripts\python.exe -m pip install tzdata
.\.venv-data\Scripts\python.exe .\scripts\prepare_city_data.py --city toronto --download-ttc
Get-ChildItem .\data\city
```

Expected files:

| File | Contents |
|---|---|
| `data/city/parking.json` | Imported OpenStreetMap parking locations |
| `data/city/gasoline.json` | Imported OpenStreetMap fuel station catalogue |
| `data/city/transit.sqlite` | Official TTC static GTFS schedule imported into SQLite |

If the OpenStreetMap import fails, the timetable can be imported independently with `--skip-osm --download-ttc`. This does not replace the missing parking and fuel catalogues. Use `--osm-json PATH` to reuse an approved cached source or `--gtfs-zip PATH` for an approved current TTC archive. Check schedule validity before demonstrating transit departures. The [real-data setup guide](docs/REAL-DATA-SETUP.md) provides full import procedures, attribution, regional coverage and quota limitations.

### 3.5 Build and start the complete system

From the repository root:

```powershell
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real config --quiet
docker compose @Real up -d --build
docker compose @Real ps
```

The first build downloads images and dependencies and initializes the databases. Allow the services to complete initialization before testing readiness. If a command fails, inspect its output rather than continuing as if startup succeeded.

Open the local application:

```powershell
Start-Process 'http://localhost:3000'
```

**Local application: [http://localhost:3000](http://localhost:3000)**

Sign in using the local authorized account created in Section 3.3. If the local Authentik database already exists and the datasets and `.env` are configured, Sections 3.3 and 3.4 need not be repeated on each startup.

### 3.6 Verify readiness and discovery

```powershell
foreach ($Port in 8081..8087) {
    try {
        $Response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/ready" -TimeoutSec 10
        Write-Host "Port ${Port}: HTTP $($Response.StatusCode)"
    } catch {
        Write-Warning "Port ${Port}: FAILED - $($_.Exception.Message)"
    }
}
Invoke-RestMethod 'http://127.0.0.1:8090/ready'
Invoke-RestMethod 'http://127.0.0.1:8090/v1/services' | ConvertTo-Json -Depth 8
```

The expected result is HTTP 200 for each microservice and a registry containing discoverable ready instances for S1–S7. A readiness response is not proof that an external provider is available; test authenticated searches separately. See [testing and validation](docs/Testing-and-Validation.md).

### 3.7 Local synthetic demonstration mode

Use the synthetic demonstration overlay when real provider data or credentials are unavailable. It configures selected services to use labelled fixtures; it is not a guaranteed fully offline installation or a substitute for real-data operation. Initial builds still need dependencies, and some features still require data sources or authentication. Use the same configured local Authentik instance.

Stop the real-data stack first if it is running, then start the demo overlay:

```powershell
docker compose @Real stop
$Demo = @('-f','docker-compose.yml','-f','docker-compose.offline-demo.yml')
docker compose @Demo config --quiet
docker compose @Demo up -d --build
docker compose @Demo ps
Start-Process 'http://localhost:3000'
```

Do not combine the real-data and offline-demo overlays. See the [demonstration runbook](docs/Remaining-Implementation-Runbook.md) for supported examples and limitations. In particular, synthetic historical traffic data is not an approved prediction model, and synthetic station data does not supply verified prices.

### 3.8 Stop or restart the local system

```powershell
docker compose @Real stop
# To restart later:
docker compose @Real up -d
```

If running demonstration mode, substitute `$Demo` for `$Real`. To rebuild after source changes, use `docker compose @Real up -d --build`. Named volumes preserve database contents. Never use `docker compose down -v` unless an intentional data reset has been authorized and appropriate backups exist.

## 4. System architecture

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
    S --> Providers[External data providers]
    Swagger[API docs gateway] -->|Find| RP
    Swagger -->|Invoke| S
```

Consumers discover logical services and healthy instances through the registry and invoke the selected instance directly over the Docker network. The registry maintains leases and publishes lifecycle events for subscribers. HAProxy routes registry requests to healthy replicas. Microservices manage domain data separately from registry storage and independently validate JWT access tokens. Shared code is packaged into the individual services, not deployed as a shared runtime process. Stateful SQLite-backed services are not assumed to support multi-host replication without a shared-state design.

See [system architecture](docs/architecture/System-Architecture.md), [Publish/Find/Subscribe](docs/architecture/Publish-Find-Subscribe.md), [dynamic provisioning](docs/architecture/Dynamic-Provisioning.md), [registry design](docs/architecture/Service-Registry.md) and [data ownership](docs/architecture/Service-Data-Ownership.md).

## 5. Microservices and local endpoints

| Service | Function | Local port |
|---|---|---:|
| [S1 Live Traffic](services/live-traffic/README.md) | Current route estimates and location-ingestion analytics | 8081 |
| [S2 Traffic Predictor](services/traffic-predictor/README.md) | Future route estimates and historical analysis | 8082 |
| [S3 Construction & Incidents](services/construction-incidents/README.md) | Provider incidents, municipal restrictions and community reports | 8083 |
| [S4 Parking](services/parking-analytics/README.md) | Nearby parking facilities and supported regional occupancy | 8084 |
| [S5 Weather](services/weather-analytics/README.md) | Weather forecasts, conditions and air quality | 8085 |
| [S6 Transit](services/transit-analytics/README.md) | Nearby stops and published departures | 8086 |
| [S7 Gasoline](services/gasoline-analytics/README.md) | Station search, delayed prices and community price reports | 8087 |
| [Service Registry](service-registry/README.md) | Registration, discovery, leases and lifecycle events | 8090 |
| API docs gateway | Discovered service APIs and Swagger | 8091 |
| [Frontend](frontend/README.md) | Dashboard and authentication | 3000 |
| Authentik | OAuth2/OIDC identity provider | 8088 |

Useful local interfaces:

- Application: <http://localhost:3000>
- Authentik administration: <http://localhost:8088/if/admin/>
- Registry Swagger: <http://localhost:8090/docs>
- Unified service Swagger: <http://localhost:8091/docs>

Local ports are bound to the host loopback interface. Backend APIs and databases are not intended to be exposed publicly on the VM. Protected business endpoints require valid credentials and permissions; readiness endpoints are not a substitute for authorization checks.

Provider route estimates are not direct GPS observations, nearby parking locations are not proof of vacancies, static transit departures are not live vehicle tracking, and delayed fuel prices are not guaranteed current prices. See [real-data configuration](docs/REAL-DATA-SETUP.md) for coverage and data semantics.

## 6. Cloud deployment and operation (project maintainers)

The existing deployment uses Compute Engine rather than Cloud Run or Kubernetes. Google Cloud hosts the application on one Ubuntu VM. Docker Compose runs the frontend, seven microservices, registry replicas, HAProxy, Authentik and their supporting databases. Caddy terminates public HTTPS and routes requests to the application and identity provider. Administrative SSH access uses Identity-Aware Proxy (IAP).

| Component | Deployment configuration |
|---|---|
| Google Cloud project | `smart-city-demo-515718` |
| VM | `smart-city-vm` |
| Zone | `northamerica-northeast2-a` (Toronto) |
| Application | [Public HTTPS URL](https://smart-city.34-130-251-79.sslip.io/) |
| Authentik administration | [HTTPS administration URL](https://auth.34-130-251-79.sslip.io/if/admin/) |
| Runtime | Docker Engine and Compose v2 |
| Reverse proxy | Caddy with trusted HTTPS certificates |
| Deployment automation | GitHub Actions, Workload Identity Federation and IAP |

Only authorized project maintainers need Google Cloud CLI access. To inspect or start the **existing** deployment, use an authenticated, authorized gcloud installation in PowerShell:

```powershell
gcloud compute ssh "Matth@smart-city-vm" --project=smart-city-demo-515718 --zone=northamerica-northeast2-a --tunnel-through-iap
```

The SSH username is the account used for the existing VM; other authorized maintainers must use their configured account and permissions. Within the VM's Bash shell:

```bash
cd ~/Smart-City-Microservices
dc() {
    sudo docker compose -f docker-compose.yml -f docker-compose.real-data.yml -f docker-compose.cloud.yml "$@"
}
dc config --quiet
dc ps
# If the existing stack is stopped and maintenance has been approved:
dc up -d
```

Use `dc logs --tail=100 SERVICE_NAME` for targeted troubleshooting. Verify the public application from a browser and check the configured OAuth discovery endpoint. The canonical issuer must match the VM configuration; same-origin embedded HTTPS authentication uses the application origin, while the separate Authentik-hosted flow uses the identity provider origin. Do not change issuer, signing-key URL, cookies or callbacks independently. Follow [authentication configuration](docs/Authentik-Migration.md) and [custom authentication design](docs/architecture/Custom-Authentication.md).

These are operation instructions for the existing deployment, not a clean-room cloud provisioning script. The VM retains its private `.env`, `docker-compose.cloud.yml`, Caddyfile, imported data and persistent volumes. These must be configured separately by authorized maintainers when recreating the deployment. Follow [CI/CD setup and recovery](docs/CI-CD.md) for identity federation, IAM, release procedures and rollback. Review and back up infrastructure changes before applying them.

Registry process redundancy does not eliminate the single-VM failure domain or the shared registry database dependency. Image updates may cause short interruptions. The source code and historical evidence do not establish the current health of the public deployment.

## 7. Testing and continuous integration

### Frontend tests and production build

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend test
npm --prefix .\frontend run build
```

### Backend tests

Run Python tests in separate component directories/environments because several services define the same top-level `app` package. For example, for Transit Analytics:

```powershell
$Root = (Get-Location).Path
py -3.12 -m venv .venv-test-transit
$Python = Join-Path $Root '.venv-test-transit\Scripts\python.exe'
& $Python -m pip install -r services/transit-analytics/requirements.txt 'pytest>=8,<9' 'PyYAML>=6,<7' 'jsonschema>=4,<5'
$env:PYTHONPATH = "$Root\services;$Root"
Push-Location services/transit-analytics
try { & $Python -m pytest -q -ra tests } finally { Pop-Location }
```

Use the corresponding component requirements and test directories for other services. See the [GitHub Actions workflow](.github/workflows/ci.yml) for shared-module and registry dependencies, the disposable PostgreSQL test configuration, frontend type checks and scaling-policy tests. Some integration cases require PostgreSQL/PostGIS or approved external infrastructure. Never point automated tests at production databases or disclose production credentials.

### CI/CD workflow

[GitHub Actions runs](https://github.com/MatthewSaccone/Smart-City-Project/actions)

Pull requests and pushes to `main` trigger automated testing. The workflow tests S1–S7, shared Python modules, the API gateway, registry, scaling policies and frontend; it also checks the frontend production build and TypeScript. Deployment is eligible only after successful CI on a trusted `main` run, when `DEPLOY_ENABLED=true` and the required Google Cloud identity federation and IAM permissions are configured. The deployment script packages the tested commit, updates the VM application, checks readiness/discovery/HTTPS and attempts rollback on failure. Existing private environment files, datasets and persistent volumes are preserved. Infrastructure and database schema changes require separate review; rollback does not undo database migrations.

Use feature branches and reviewed pull requests. Check actual workflow results and skipped tests before claiming success. See [CI/CD documentation](docs/CI-CD.md) for configuration, access controls, operational restrictions and recovery.

## 8. Operational verification and demonstration

Use the following acceptance checks when evaluating the system. These are instructions, not a claim that each check has passed on the current deployment.

| Scenario | Expected evidence |
|---|---|
| Start application | Successful Compose startup and readiness for S1–S7 |
| Cloud access | Public HTTPS page loads with a trusted certificate |
| Authentication | Authorized user signs in; invalid credentials and unauthorized requests are rejected |
| Service operation | Each service accepts valid inputs and returns source-labelled results or an explicit unavailable response |
| Runtime discovery | New supported service instance registers, becomes discoverable and can be removed |
| Registry failover | Discovery continues through the available registry replica after a controlled failure |
| Continuous integration | Required test/build jobs pass |
| Continuous deployment | Successful eligible release updates the VM and passes deployment checks |
| Independent operation | Hosted application remains accessible with the local stack stopped |

For controlled local S1 provisioning and registry failover demonstrations, consult [the operator runbook](docs/Remaining-Implementation-Runbook.md) and [scaling scripts](scripts/README.md). Execute these only in an authorized environment with recovery steps available. Record actual results, not hypothetical successes, and redact sensitive information. Historical evidence is retained in `test-results/` and the supporting documentation.

## 9. Repository structure

| Directory | Contents |
|---|---|
| `frontend/` | Next.js UI, server-side authentication and discovery routes, tests |
| `services/` | Seven independently built microservices |
| `services/shared/` | Shared Python runtime code and tests |
| `service-registry/` | Registry service, repositories and tests |
| `api-docs/` | Discovered OpenAPI aggregation and request proxy |
| `shared/` | Versioned machine-readable API contracts (not the Python package) |
| `haproxy/` | Registry routing configuration |
| `scripts/` | Data import, deployment, authentication and scaling tools |
| `infrastructure/` | Authentik scope mapping and additional infrastructure design artefacts |
| `docs/` | Requirements, architecture, interfaces, runbooks and coursework evidence |
| `test-results/` | Historical verification evidence |
| `.github/workflows/` | CI/CD automation |

## 10. Troubleshooting

| Problem | Recommended action |
|---|---|
| Docker unavailable | Start Docker Desktop; verify `docker compose version` and Linux container mode. |
| Required environment setting missing | Compare private `.env` against `.env.example`; use `config --quiet`. |
| Container unhealthy or missing | Run `docker compose @Real ps` and `docker compose @Real logs --tail=100 SERVICE_NAME`. Check the service's prerequisites. |
| Redirect URI error | Verify strict callback, client ID, issuer and hostname settings. Do not use wildcard callbacks. |
| Login or authorization failure | Check provider flow, scope mapping, group memberships and policy bindings in Authentik. Use consistent `localhost` URLs locally. |
| Provider error or empty results | Check key configuration, source coverage, usage limits and request inputs. |
| Transit timetable missing or expired | Refresh the approved GTFS dataset using the data-import guide. |
| Fuel/parking unavailable | Verify catalogue import and coverage; missing prices or occupancy are not zero values. |
| CI tests fail | Inspect failed job logs and fix the cause; do not bypass the deployment gate. |
| Cloud application inaccessible | Contact the maintainers; check VM status, Caddy, Authentik, deployment logs and readiness. Use local mode if necessary. |

Do not delete persistent volumes to resolve an ordinary startup problem. Do not include passwords, tokens, API keys, cookies or private backups in troubleshooting output or submission screenshots.

## 11. Supporting documentation

- [Documentation index](docs/README.md)
- [Requirements and architecturally significant requirements](docs/requirements/Requirements-and-ASRs.md)
- [System architecture](docs/architecture/System-Architecture.md)
- [Publish/Find/Subscribe architecture](docs/architecture/Publish-Find-Subscribe.md)
- [Dynamic provisioning](docs/architecture/Dynamic-Provisioning.md)
- [API standards](docs/api/API-Standards.md) and [API contracts](shared/api-contracts/)
- [Real-data configuration and source limitations](docs/REAL-DATA-SETUP.md)
- [Authentik setup and verification](docs/Authentik-Migration.md)
- [Custom authentication](docs/architecture/Custom-Authentication.md)
- [Testing and validation](docs/Testing-and-Validation.md)
- [CI/CD setup and recovery](docs/CI-CD.md)
- [Operational scripts](scripts/README.md)

Dated implementation reports, earlier runbooks and infrastructure designs may describe historical approaches rather than the deployed system. For current execution use this README, the actual Compose files and the current operational guides. The repository excludes private credentials, database backups, local datasets, build caches and installed dependencies.
