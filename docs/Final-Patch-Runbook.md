# Smart City Microservices — local and GKE verification runbook

## Before starting (Windows PowerShell)

Use your existing working Authentik `.env`, not the example values. The clean archive deliberately omits it. Back up the current repository and database volumes; do not overwrite existing credentials or run `docker compose down -v`. Docker Desktop (Linux containers), Compose v2, PowerShell, Git, Python 3.12, Node 22/npm and network access for image/package pulls are required. Recommended development host: 4+ CPU cores, 16 GB RAM, 20+ GB free disk; these are planning estimates, not measured minimums. Ensure ports 3000, 8081–8091 are free. Use existing Authentik OAuth2 public client, issuer, audience and scope; allow redirect `http://localhost:3000/api/auth/callback`. Check existing Authentik configuration before startup. Build may need network access for Next font assets.

```powershell
cd "$HOME\OneDrive\Desktop\CS4471\Smart-City-Microservices"
docker compose config --quiet
docker compose up -d --build
docker compose ps
Invoke-RestMethod http://127.0.0.1:8090/ready
Invoke-RestMethod http://127.0.0.1:8090/v1/services | ConvertTo-Json -Depth 8
```

Do not print `docker compose config` without `--quiet` or send its output: expanded values can include credentials. S2 will correctly be unavailable without a historical dataset or approved model. For an explicitly synthetic, opt-in historical-data demo only, use `docker compose -f docker-compose.yml -f docker-compose.discovery-demo.yml up -d --build traffic-predictor`. It does not install an approved forecast model. S7 now supports fuel station queries and authenticated price reports; see `Remaining-Implementation-Runbook.md` for catalogue setup. S1 needs the existing traffic database and real/seeded observations for business results; no observations are fabricated here. S4/S6 bundled fixtures may differ from real city conditions. Check actual response provenance before presenting data. Other service readiness depends on existing dependencies.

Visit `http://localhost:3000` (dashboard), sign in with Authentik, select an address, search for a registered service, submit a supported request and inspect the displayed selected instance ID. Swagger at `http://localhost:8091/docs` supports existing Authentik flow. Do not launch the frontend separately on the host when using private container IP discovery; use the Compose frontend.

## Live service provisioning

```powershell
# Keep a separate terminal open to observe the real event stream.
curl.exe -N http://127.0.0.1:8090/v1/events
```

```powershell
# In a second terminal; only one original S1 instance should be registered.
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\provision.ps1 -Action Demo -Service live-traffic
# Or use two manual actions for screenshots:
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\provision.ps1 -Action Start -Service live-traffic
# Note the exact instance container name returned by Start.
Invoke-RestMethod http://127.0.0.1:8090/v1/services/live-traffic | ConvertTo-Json -Depth 8
1..8 | ForEach-Object { (Invoke-WebRequest http://127.0.0.1:8091/s1/health -UseBasicParsing).Headers['X-Service-Instance'] }
# Replace the value with the printed name, do not remove the original service.
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\provision.ps1 -Action Remove -Service live-traffic -InstanceName 'scms-extra-live-traffic-REPLACE'
Invoke-RestMethod http://127.0.0.1:8090/v1/services/live-traffic | ConvertTo-Json -Depth 8
```

Health requests prove routing only; additionally use a valid token via Swagger or dashboard for business evidence. If S1 database or Authentik is unavailable, fix readiness before demo. S7 is now stateful, so only S1 is enabled for replica demonstrations. Use the S7 business endpoints to demonstrate its functionality separately. The controller has no web endpoint and needs local Docker privileges, which are equivalent to elevated host access. Its allowlist and container-label check reduce accidental impact, not hostile operator privileges.

## Registry failover, crash expiry and PostgreSQL outage

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\registry-failover.ps1
# Graceful deprovision of original service (ensure teammates agree):
docker compose stop gasoline-analytics
Invoke-RestMethod http://127.0.0.1:8090/v1/services | ConvertTo-Json -Depth 5
docker compose start gasoline-analytics
# Unexpected crash: temporarily disable restart for this container to observe expiration.
$id = docker compose ps -q gasoline-analytics
docker update --restart=no $id
docker kill $id
Start-Sleep -Seconds 17
Invoke-RestMethod http://127.0.0.1:8090/v1/services | ConvertTo-Json -Depth 5
docker update --restart=unless-stopped $id
docker compose start gasoline-analytics
```

For storage failure, in an isolated local deployment stop `postgres`, observe `/ready` on the registry failing and no healthy HAProxy backend, then restart `postgres` and verify readiness/catalogue recovery. Do not expect registry failover to mask a shared database outage. Test temporary registry outage by stopping both registry APIs, then restarting; watch registration recovery. Keep database volumes intact. Capture screenshot annotations: original list, Find URL, selected instance ID, both replicas, drain event, remaining instance, failover, and successful protected service response. Redact tokens, secrets and passwords.

## Automated tests

Create and activate a virtual environment and install the relevant service requirements. From each service directory run `python -m pytest -q tests` with `PYTHONPATH` pointing to its own directory and `services` shared directory. Run registry tests from `service-registry`; PostgreSQL integration tests require `TEST_REGISTRY_DATABASE_URL` pointing to a disposable PostgreSQL database (never production). For frontend: `cd frontend; npm ci; npm run lint; npx tsc --noEmit; node --test tests/discovery.test.mjs; npm run build`. Run `python infrastructure/kubernetes/discovery/validate.py` with PyYAML installed. See `docs/Final-Patch-Implementation-Report.md` for observed results. Docker/HAProxy/GKE validation remains to run.

## Candidate GKE deployment (not deployed)

Use an authorized Google Cloud project and existing GKE cluster. Provision private reachable PostgreSQL databases for registry, S1 and S2, and PostGIS for S3. Seed actual S2 history/model when available. Configure an existing HTTPS Authentik instance and public client with approved frontend callback. Store registry key and DB URLs in a namespace Secret using your secure secret provisioning method; required keys are `REGISTRY_API_KEY`, `REGISTRY_DATABASE_URL`, `S1_DATABASE_URL`, `S2_DATABASE_URL`, `INCIDENTS_DATABASE_URL`; optional keys are `PARKING_DATABASE_URL`, `WEATHER_DATABASE_URL`, `S2_MODEL_VERSION`. Do not commit the Secret or print it. Use an Artifact Registry repository with push access and an approved node service account with pull access. Update placeholders in the ConfigMap and image references via Kustomize. Example commands (replace project, cluster, zone/region, repository and tag):

```powershell
$Project='YOUR_PROJECT'; $Region='northamerica-northeast2'; $Cluster='YOUR_CLUSTER'; $Repo='YOUR_REPOSITORY'; $Tag='discovery-v1'
gcloud config set project $Project
gcloud container clusters get-credentials $Cluster --region $Region --project $Project
gcloud auth configure-docker "$Region-docker.pkg.dev"
$Prefix="$Region-docker.pkg.dev/$Project/$Repo"
$Services=@('live-traffic','traffic-predictor','construction-incidents','parking-analytics','weather-analytics','transit-analytics','gasoline-analytics')
foreach($s in $Services){ docker build -t "$Prefix/${s}:$Tag" -f "services/$s/Dockerfile" services; if($LASTEXITCODE){throw 'build failed'}; docker push "$Prefix/${s}:$Tag"; if($LASTEXITCODE){throw 'push failed'} }
foreach($entry in @(@('registry','service-registry'),@('api-docs','api-docs'),@('frontend','frontend'))){ docker build -t "$Prefix/$($entry[0]):$Tag" $entry[1]; if($LASTEXITCODE){throw 'build failed'}; docker push "$Prefix/$($entry[0]):$Tag"; if($LASTEXITCODE){throw 'push failed'} }
kubectl create namespace smart-city --dry-run=client -o yaml | kubectl apply -f -
# Provision scms-secrets in smart-city securely before applying. Edit a temporary copy of platform.yaml.
$File=Join-Path $env:TEMP 'scms-platform.yaml'
(Get-Content infrastructure\kubernetes\discovery\platform.yaml -Raw).Replace('scms/',"$Prefix/").Replace(':replace-me',":$Tag") | Set-Content $File
# Replace auth.example.invalid with actual HTTPS Authentik host and verify config in the temporary file.
notepad $File
kubectl apply --dry-run=server -f $File
kubectl apply -f $File
kubectl -n smart-city get deployments,pods,svc
kubectl -n smart-city rollout status deployment/registry
kubectl -n smart-city port-forward svc/frontend 3000:3000
# In another terminal, authorized operator:
kubectl -n smart-city port-forward svc/service-registry 8090:8080
Invoke-RestMethod http://127.0.0.1:8090/v1/services | ConvertTo-Json -Depth 8
kubectl -n smart-city scale deployment/live-traffic --replicas=2
kubectl -n smart-city rollout status deployment/live-traffic
Invoke-RestMethod http://127.0.0.1:8090/v1/services/live-traffic | ConvertTo-Json -Depth 8
kubectl -n smart-city scale deployment/live-traffic --replicas=1
```

The cluster administrator should bind `scms-replica-operator` to the appropriate authorized human/service identity only; it grants scale updates to S1 and read-only pod inspection in the namespace. Do not use cluster-admin for a controller. The candidate manifests use ClusterIP readiness routing instead of HAProxy (two registry pods). The existing S1 HPA can be applied separately *after* manual scale verification and CPU/load testing; do not run manual scaling and an HPA concurrently. Other HPA prototypes require service state review. GKE ingress/TLS, persistent domain storage configuration, external database provisioning, Authentik and network policies must be verified in the actual cluster. No cloud deployment or cloud performance claim is made.
