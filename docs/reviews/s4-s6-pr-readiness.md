# S4 and S6 PR readiness — November 29, 2026

The combined changes are prepared on `s4-s6-refinements-aaliyan` in
`D:\CSprojects\Smart-City-Project-Review`, based on fetched main `53708f2`.
At this pre-commit review checkpoint, no commit, push, pull request, merge to main
or shared deployment had been performed.
The original parking and transit worktrees remain intact.

## Result and scope

Both services pass their backend suites, production dashboard workflows, Docker
recovery checks and documented local performance workloads. The production frontend
build and the repository's Python 3.12 CI compile check pass.

Whole-frontend lint has one existing error in main's unchanged
`frontend/src/app/CityShell.tsx:65`: synchronous `setPlace(saved)` in an effect.
It also reports the existing unused `inputStyle` warning on the S2 page. Lint on
the six S4/S6 frontend files passes. These shared files are outside this PR's code
scope; the full repository lint result must not be described as green.

The implementation changes are confined to the two service directories and six
service-owned frontend files. This review document is the only added shared-doc
path. Shared authentication, map/layout/geocoding components, registry, root Compose,
contracts, infrastructure/autoscaling, S1/S2 and T009 are preserved from main.

## Findings fixed during the final sweep

- A temporary S4 SQLite failure could permanently replace the configured cache
  with a disabled cache, or prevent unchanged snapshots from ever being persisted.
  Connection/schema initialization is now retryable. Aggregate and stream writes
  retry unchanged revisions with their original receipt timestamps, retain bounded
  pending snapshots, and run outside the API read lock. Five new regression cases
  reproduced the failures before the fix and pass afterward.
- Main now enables S4/S6 autoscaling. An address resolved on one instance could
  fail on another because selection IDs were process-local. Both nearby APIs now
  accept a validated coordinate pair as an alternative to the existing ID. The
  dashboards pass their explicitly selected point, so no shared selection cache
  or routing-affinity change is required for that flow. Real HTTP checks resolve
  on A and query a separately started B while the provider is unavailable.
- Both pages reuse main's selected map location through the existing context and
  an explicit button. This avoids a second lookup without modifying shared code.
  Caller-supplied points are labeled `user_selected_coordinates`, with null lookup
  time/ID; real lookup metadata stays with the original page selection. Partial,
  conflicting and out-of-range coordinate inputs are rejected.
- S4's browser request now has a 20-second bound and actionable connection/timeout
  messages, matching S6's existing behavior. Production browser checks were added
  to the verification tools, including map reuse and coordinate validation.
- Latest main's shared layout resolves the former production-build blocker. Both
  static service pages and both session handlers compile and run in production mode.

The earlier refinement changes remain included: natural search, explicit ambiguity
handling, readable facility/arrival details, timestamps and honest missing data,
source/cache fallback, calendar/loop validation, bounded geocoding, worker-pool
execution, API validation and accessibility. Their per-file inventories are in the
historical [S4 review](../../services/parking-analytics/REFINEMENT.md) and
[S6 review](../../services/transit-analytics/REFINEMENT.md). Their dated results do
not replace the fresh evidence below.

## Task coverage

| Tasks | Current result |
|---|---|
| T039–T043 | Parking search, estimator, selected-facility fees/rates/occupancy and independent freshness metadata verified; natural address/map search added |
| T044 | Contract workload of 25 simultaneous estimators plus facility reads measured; no invented estimator deadline |
| T045 | Live/source and database outages, retained information, restart/recovery and temporary cache-write recovery verified |
| T054–T060 | Transit events, delays, 60-second freshness, structured disruptions/cancellations, schedule fallback and nullable occupancy verified |
| T061 | 50 simultaneous arrival requests measured against the 1,500 ms arrival target |
| T062 | Existing geographic routes/stops plus name, route-to-stop and address/map discovery verified |

These are bounded local acceptance results. Simulated datasets remain labeled;
operator data and production capacity are not certified.

## Fresh verification

| Check | Actual result |
|---|---|
| Full S4 pytest suite | **185 passed**, 1 existing deprecation warning, 73.39 s |
| Full S6 pytest suite | **200 passed**, 1 existing deprecation warning, 33.39 s |
| S4 production Next/Chrome workflow | **9 groups passed**, no uncaught browser exceptions |
| S6 production Next/Chrome workflow | **9 groups passed**, no uncaught browser exceptions |
| Production frontend build | Passed, including both new service pages and handlers |
| S4/S6 frontend lint and TypeScript | Passed |
| Whole-frontend lint | Existing main error and unrelated warning described above |
| Python 3.12 compileall for all services and registry | Passed in an isolated container with read-only source mounts and networking disabled |
| Combined root/S4 database/cache/S6 Compose config | Passed using example settings and a temporary password placeholder; shared stack not started |
| Native two-instance point lookup during provider outage | Passed for both services; no additional geocoder calls |
| S4 Docker database outage/restart/reconnect | Passed; catalog, prices, occupancy and original timestamps retained |
| S6 Docker source outage/restart/recovery | Passed; schedule, original timestamps and fallback retained |
| Registry integration | Registration/heartbeats pass for both; S6 deregistration on shutdown explicitly verified; **21 registry regression tests passed in each Docker stack** |

Browser and HTTP tools use genuine temporary RSA/JWKS identities through the normal
shared verifier and session helper. They do not exercise actual Authentik OAuth
login/refresh. Geocoding is a local HTTP fixture; these checks send no public
geocoder load. Both production pages were tested with 390px layouts, native labels,
keyboard selection, focus movement, failures, data labels and unknown values.

### Performance

Tests ran sequentially on the local Windows host with a Python 3.11.9 client and
one service worker; Docker services use Python 3.12. JWT/connection paths were
warmed. No before/after speedup or production-scaling claim is made.

S4: three simulated facilities, 1,000 observations per estimate, three warmup and
three measured rounds, **25 estimators plus five read clients**, 75 measured estimates.

| S4 measurement | Native | Docker |
|---|---:|---:|
| Populated facility search p95/max under load | 366.433 ms | 271.512 ms |
| Empty search max under load | 186.828 ms | 85.355 ms |
| Facility detail max under load | 18.833 ms | 16.328 ms |
| Estimation p95/max | 388.212 / 402.501 ms | 302.386 / 317.746 ms |
| Peak simultaneous estimators | 25 | 25 |
| Errors | 0 | 0 |
| T040/T044 local checks | Pass | Pass |

S6: 169 simulated daily trips, four stops and three routes; 20 serial arrivals,
three waves of **50 arrivals**, three waves of **50 mixed reads**, 195 measured
arrivals per run. Every measured arrival met 1,500 ms; no HTTP errors/timeouts.

| S6 arrival measurement | Native, 5 s refresh | Native stress, 0.1 s | Docker, 0.2 s |
|---|---:|---:|---:|
| Arrival-only waves p95 | 238.745 ms | 261.139 ms | 275.381 ms |
| Arrival-only waves max | 272.672 ms | 290.733 ms | 319.015 ms |
| Mixed-workload arrival max | 290.946 ms | 367.004 ms | 286.411 ms |
| Peak simultaneous requests | 50 | 50 | 50 |
| T055/T061 local checks | Pass | Pass | Pass |

The refresh settings are different test conditions, not a controlled performance
comparison. Source freshness and actual observation times were not fabricated.

Evidence:
[S4 HTTP](../../services/parking-analytics/pr-readiness-http.json),
[S4 Docker](../../services/parking-analytics/pr-readiness-docker.json),
[S4 production browser](../../services/parking-analytics/pr-readiness-dashboard.json),
[S6 HTTP](../../services/transit-analytics/pr-readiness-http.json),
[S6 normal benchmark](../../services/transit-analytics/pr-readiness-performance.json),
[S6 Docker](../../services/transit-analytics/pr-readiness-docker.json),
[S6 production browser](../../services/transit-analytics/pr-readiness-dashboard.json).

## Reproduce the checks

Run each service's pytest command separately because they have independent `app`
packages. Run load verifiers sequentially for useful latency measurements.

```powershell
Set-Location D:\CSprojects\Smart-City-Project-Review
$python = 'D:\CSprojects\Smart-City-Project\.venv\Scripts\python.exe'
& $python -m pytest -c services/parking-analytics/pytest.ini services/parking-analytics/tests -q --durations=5
& $python -m pytest -c services/transit-analytics/pytest.ini services/transit-analytics/tests -q --durations=5
& $python services/parking-analytics/tools/verify_refinement.py --output services/parking-analytics/pr-readiness-http.json
& $python services/transit-analytics/tools/verify_refinement.py --output services/transit-analytics/pr-readiness-http.json
& $python services/transit-analytics/tools/benchmark.py --spawn-local --output services/transit-analytics/pr-readiness-performance.json
& $python services/parking-analytics/tools/verify_refinement.py --docker --output services/parking-analytics/pr-readiness-docker.json
& $python services/transit-analytics/tools/verify_refinement.py --docker --output services/transit-analytics/pr-readiness-docker.json
Set-Location frontend
npx.cmd eslint src/app/api/parking/route.ts src/app/api/transit/route.ts src/app/services/parking-analytics src/app/services/transit-analytics
npx.cmd next typegen
npx.cmd tsc --noEmit
npm.cmd run build
Set-Location ..
& $python services/parking-analytics/tools/verify_dashboard.py --production --output services/parking-analytics/pr-readiness-dashboard.json
& $python services/transit-analytics/tools/verify_dashboard.py --production --output services/transit-analytics/pr-readiness-dashboard.json
```

The production browser checks require Chrome/Chromium and an existing successful
frontend build. Tools start and remove their own test processes/stacks/data only.
The real shared stack is not deployed or changed.

## Run both services for a demonstration

Use separate PowerShell terminals rooted at the review worktree. Configure the
team's actual Authentik instance; the values below match the repository's local
setup, not a new identity provider. In each backend terminal:

```powershell
Set-Location D:\CSprojects\Smart-City-Project-Review
$python = 'D:\CSprojects\Smart-City-Project\.venv\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path .\services).Path
$env:APP_ENV = 'development'
$env:REGISTRY_URL = ''
$env:JWT_ISSUER = 'http://localhost:8088/application/o/smart-city/'
$env:JWT_AUDIENCE = 'smart-city-api'
$env:JWT_JWKS_URL = 'http://localhost:8088/application/o/smart-city/jwks/'
```

For the fixture S4 demo, set `$env:PARKING_DATABASE_URL=''` and
`$env:PARKING_CACHE_PATH='services/parking-analytics/data/parking.sqlite'`, then run:

```powershell
& $python -m uvicorn app.main:app --app-dir services/parking-analytics --host 127.0.0.1 --port 8084
```

For S6 in the other terminal, set
`$env:TRANSIT_DATABASE_PATH='services/transit-analytics/data/transit.sqlite'`, then run:

```powershell
& $python -m uvicorn app.main:app --app-dir services/transit-analytics --host 127.0.0.1 --port 8086
```

In a third terminal:

```powershell
Set-Location D:\CSprojects\Smart-City-Project-Review\frontend
$env:FRONTEND_PUBLIC_URL = 'http://localhost:3000'
$env:PARKING_API_URL = 'http://127.0.0.1:8084'
$env:TRANSIT_API_URL = 'http://127.0.0.1:8086'
npm.cmd run dev -- --hostname localhost --port 3000
```

Open `/services/parking-analytics` and `/services/transit-analytics` on localhost:3000.
Sign in through the existing Authentik link. S4 has Toronto fixtures; S6 has example
London stops plus one Toronto stop. Use `100 King Street W, Toronto, ON` for S4 or
`Central Station`/route `5` for S6. Existing map selections can be explicitly reused;
an uncovered area returns a clear empty result. For Docker, follow each service's
README and existing overlays with your real development secrets.

## Limits and publication checkpoint

- Whole-frontend lint needs the shared main issue above resolved by its owner or
  a separately authorized shared change. The repository CI currently checks Python
  compilation; a passing CI badge does not imply full frontend lint passed.
- Actual Authentik login/refresh, operator feeds, licensing, gateway routing for
  new paths and deployment configuration remain integration dependencies. The
  server-side dashboard URLs must point at the intended services; in containers,
  use their internal origins rather than localhost.
- Data is simulated and coverage is small. S6 consumes upstream-normalized UTC
  calendars; it has no raw GTFS/Realtime/DST adapter. Its fixture horizon still
  ends at `2027-01-01T00:00:00Z` and was not silently extended.
- Coordinate queries remove instance-local selection dependence. Per-instance
  provider quotas and storage still need an appropriate deployment arrangement;
  actual Kubernetes scaling and production-sized datasets were not load-tested.
- Cold JWKS/network/OAuth latency and public geocoder availability are outside the
  local warmed fixture benchmarks. Existing deprecation warnings remain.

Review this combined branch before committing/publishing. The original worktrees
were preserved rather than reset, stashed or overwritten. New fixes live in the
combined review worktree; committing or pushing an original branch would omit them.

Pre-commit Git checks: HEAD, local main and fetched origin/main all match `53708f2`.
There are **70 changed/new files: 23 tracked modifications and 47 additions**;
the index is empty. The changed-path allowlist and tracked/new-file whitespace
checks pass. SHA-256 comparison confirms all **30 original S4 files and 32 original
S6 files** and both original branch/file sets are unchanged. A single path-specific
Git `safe.directory` entry was added for the new worktree under the user's Windows
account, and Git status was verified under that account. No wildcard trust was added.
