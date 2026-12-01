# Remaining implementation — operator runbook (Windows PowerShell)

Keep the working `.env` and existing Git history. Back up source/database volumes first.
Never use `docker compose down -v` on a database you wish to retain. Apply the cumulative
changes-only archive at the repository root; review `git status` and `git diff` before committing.
Do not paste expanded Compose configuration, tokens or passwords into screenshots.

## 1. Start an explicitly synthetic classroom demonstration

Use the existing working Authentik configuration and database passwords. From repository root:

```powershell
$Demo = @('-f','docker-compose.yml','-f','docker-compose.offline-demo.yml')
docker compose @Demo config --quiet
docker compose @Demo up -d --build
docker compose @Demo ps
Invoke-RestMethod http://127.0.0.1:8090/ready
Invoke-RestMethod http://127.0.0.1:8090/v1/services | ConvertTo-Json -Depth 8
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\verify-platform.ps1
```

The last script checks that each of S1–S7 has at least one discoverable instance and that
the gateway's selected instance is ready. It fails if any service is missing.
Do not claim the platform passes unless it actually exits successfully.
The overlay selects the existing S2 historical test dataset, S5's simulated provider and
S7's synthetic station catalogue. It does not create a forecast model or fake live prices.
S7 demo reports are stored separately from the real S7 database. S4 and S6 use their
existing simulated fixtures. S6's bundled timetable has a fixed validity window; replace it
with an approved current schedule when expired. S1 needs actual user location updates or an
approved ingestion source; absent data must remain absent.

Visit http://localhost:3000 and sign in. Registry API docs: http://localhost:8090/docs.
Unified domain Swagger: http://localhost:8091/docs.

## 2. S7 business demonstration

Open Gasoline Price Analytics, search around latitude 43.0096, longitude -81.2737,
radius 2500 m, fuel grade `regular_87`. The synthetic station catalogue starts with no prices.
Use the report form to enter `demo-station-a` and an illustrative value such as 1.659,
then `demo-station-b` and an illustrative value such as 1.699. Search or compare again.
Results identify the stations as synthetic and quotes as unverified user reports.
A repeat after a successful submission is a new report; a retry of an ambiguous failure
retains the idempotency key in the same form.

Equivalent commands require a real authorized Authentik access token in your shell.
Set `SCMS_ACCESS_TOKEN` using your existing token acquisition instructions; do not store
it in source code or show it on slides.

```powershell
$Headers = @{Authorization="Bearer $env:SCMS_ACCESS_TOKEN"}
$Base='http://127.0.0.1:8091/s7'
$Query='latitude=43.0096&longitude=-81.2737&radius_m=2500&fuel_type=regular_87'
Invoke-RestMethod "$Base/v1/gas-stations?$Query" -Headers $Headers
$ReportHeaders=@{Authorization=$Headers.Authorization;'Idempotency-Key'=[guid]::NewGuid().ToString()}
$Body=@{fuel_type='regular_87';price_per_litre=1.659;currency='CAD'} | ConvertTo-Json
Invoke-RestMethod "$Base/v1/gas-stations/demo-station-a/price-reports" -Method Post -Headers $ReportHeaders -ContentType 'application/json' -Body $Body
# Replay the same request with the same key to verify same report ID.
Invoke-RestMethod "$Base/v1/gas-stations/demo-station-a/price-reports" -Method Post -Headers $ReportHeaders -ContentType 'application/json' -Body $Body
$ReportHeaders['Idempotency-Key']=[guid]::NewGuid().ToString()
$Body=@{fuel_type='regular_87';price_per_litre=1.699;currency='CAD'} | ConvertTo-Json
Invoke-RestMethod "$Base/v1/gas-stations/demo-station-b/price-reports" -Method Post -Headers $ReportHeaders -ContentType 'application/json' -Body $Body
Invoke-RestMethod "$Base/v1/gas-prices/comparisons?$Query" -Headers $Headers | ConvertTo-Json -Depth 8
docker compose @Demo restart gasoline-analytics
# Once ready and registered again, repeat search to verify reports persist.
```

Real catalogue: create your own licensed catalogue JSON using the schema in
`services/gasoline-analytics/catalogue/DEMO_ONLY.json`, with actual source attribution,
station identifiers and coordinates. Start the base Compose configuration without the demo overlay.
Use `docker compose cp C:\data\gas-stations.json gasoline-analytics:/tmp/stations.json`
then `docker compose exec gasoline-analytics python -m app.import_catalogue /tmp/stations.json`.
It is safe to start with an empty catalogue; readiness is 503 until an import succeeds.
S7 does not supply a verified station feed or price provider.

## 3. S2 historical data and real forecasts

The offline demo allows historical analysis, not forecasting. Select Traffic Predictor and
use the historical patterns form near 43.0096, -81.2737. The existing historical fixture is
synthetic, dated November 2026 and marked stale as appropriate; the UI displays the
`X-Data-Mode: synthetic-demo` marker. Forecast endpoints must still return 503 without an
approved unexpired model.

For real Toronto data, do not combine the offline demo overlay with the database overlay.
Use the existing S2 importer and model builder; review `services/traffic-predictor/S2_README.md`.
Supply the real summary and raw traffic speed CSVs and the existing S2 database password
(URL-safe). Set the password in your local environment or `.env` securely.

```powershell
$S2=@('-f','docker-compose.yml','-f','docker-compose.s2-db.yml','-f','docker-compose.s2-integration.yml')
docker compose @S2 config --quiet
docker compose @S2 up -d s2-postgres
# In a local Python environment with S2 requirements installed:
# Set S2_DATABASE_URL to the host-accessible URL for port 55432, with URL-encoded password.
python services/traffic-predictor/scripts/import_toronto_midblock.py --summary 'C:\data\svc_summary_data.csv' --speed 'C:\data\svc_raw_data_speed_2025_2029.csv' --source-timezone America/Toronto --strict
python services/traffic-predictor/scripts/build_s2_baseline.py --model-version toronto-p75-candidate-v1 --cutoff 2026-08-01T00:00:00Z --validation-end 2026-10-01T00:00:00Z --output s2-p75-validation.json
$env:S2_MODEL_VERSION='toronto-p75-candidate-v1'
# Remove the host URL so the integration overlay supplies the internal database address.
Remove-Item Env:S2_DATABASE_URL -ErrorAction SilentlyContinue
docker compose @S2 up -d --build traffic-predictor
```

Choose cutoff/validation dates appropriate to the actual dataset. Review evaluation metrics;
the builder deliberately does not approve its own model. An authorized reviewer must approve
a model only after meeting the team's quality criteria. For a controlled local-only preview,
the existing `APP_ENV=development` and `S2_EXPERIMENTAL_PREVIEW=1` flags may be used; label all
preview forecasts experimental. Do not set approval to true just to obtain a successful response.

## 4. Dynamic provisioning and failure acceptance

In a separate terminal:

```powershell
curl.exe -N http://127.0.0.1:8090/v1/events
```

In the main terminal (requires exactly one registered original S1 instance):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\provision.ps1 -Action Demo -Service live-traffic
powershell -ExecutionPolicy Bypass -File .\scripts\scaling\registry-failover.ps1
```

Set a valid `SCMS_ACCESS_TOKEN` before running `provision.ps1` if you want it to distribute
authenticated S1 area-congestion requests instead of health probes. The script prints the instance
counts, not the token. S7 is stateful, so the supported replica demonstration is restricted to S1.
Graceful stop/start and crash lease expiry can still be demonstrated with a single S7 instance.
Use the earlier `Final-Patch-Runbook.md` for recovery steps. Do not stop databases in shared or
production environments.

## 5. Cloud and acceptance

Candidate GKE manifests now include an S7 single-replica deployment with a persistent
ReadWriteOnce PVC. Load a licensed catalogue via an authorized operator, or explicitly
configure the demo catalogue only for a classroom test. SQLite is not a multi-node shared DB.
Only S1 is authorized by the namespace scaling Role. S2 real history/model and external
PostgreSQL/PostGIS, Authentik, image tags, HTTPS ingress, GKE access and all cloud validation
remain operator prerequisites. Follow the earlier GKE runbook for actual deployment and
server-side dry-run. Do not claim cloud success on the basis of YAML validation.

## 6. Capture final-report evidence

Record actual startup output, registry Find results, service URLs, SSE lifecycle events,
two live S1 instances and selected instance IDs, deregistration, continued original S1 access,
registry failover and successful Authentik-protected business requests. Capture S7 search,
two reports, comparison and restart persistence. Label synthetic data and redact all credentials.
Do not claim an unexecuted deployment or unverified performance target.
