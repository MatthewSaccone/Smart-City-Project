# S6 refinement review

> Historical Phase 2 snapshot at `0ed204a`. For the combined latest-main review,
> map/replica integration and current test/build results, see
> [S4/S6 PR readiness](../../docs/reviews/s4-s6-pr-readiness.md).

Phase 2 was explicitly authorized after the S4 review. S6 work is isolated on
`transit-analytics-aaliyan` in `D:\CSprojects\Smart-City-Project-S6`, based on
fetched main `0ed204a` (the team's Authentik migration). S4's uncommitted work
remains in the original `D:\CSprojects\Smart-City-Project` worktree. No commit,
push, merge to main, shared deployment or pull request has been created.

## Findings and fixes

### Correctness and reliability

- The original dashboard required an internal stop ID and its S6 form was disabled.
  New service-owned discovery operations and a dedicated S6 page make stops usable
  by name, route number/name or a selected address/place, with no manual coordinates.
- Valid source data could be rejected when the optional SQLite cache could not be
  written. New snapshots now become readable in memory first, persistence does not
  hold the read lock, and failed writes retry with the original receipt time.
- An unreadable/corrupt optional cache could prevent startup despite valid source
  files. Startup now continues from valid files, retaining the database object so
  later background refresh can initialize/recover persistence. With neither usable
  sources nor valid retained data, readiness still correctly returns 503.
- A loop trip can visit one stop twice. The normalized live-update format does not
  identify a stop sequence, so one update was incorrectly applied to both visits.
  Ambiguous live input is now rejected; each published scheduled visit remains
  available without an invented prediction or duplicate derived delay.
- Known stops without advertised trips were silently omitted from geographic/name
  search. They are now discoverable with empty route/mode lists when no mode filter
  is requested. No route or service is invented; arrivals can truthfully be empty.
- A mode-filtered stop result could omit names for other routes shown on its
  arrival board. New discovery results retain matching `route_ids`/`modes` and
  supply full `serving_routes` metadata for all advertised arrivals at that stop.
- Boolean measurements could be converted to zero/one by numeric coercion.
  Passenger count, capacity and percentage now reject booleans; missing values stay
  null and genuine numeric zero remains supported.
- Exception-only service calendars can now declare operating dates without a
  fabricated weekday. Whitespace-only stop/agency/route labels and alert messages
  are rejected. Existing overnight service and calendar exceptions are retained.
- Opaque IDs containing slashes can now be selected through the arrival path.
  FastAPI's generated contract path and parameter names are unchanged.
- The five-minute past-start allowance is checked against request receipt rather
  than a later evaluation time, so processing delay cannot invalidate its boundary.
- Clock rollback cannot turn future-dated retained live observations/receipt times
  into fresh predictions. The service uses the published schedule instead.
- The team's new 401/403 responses previously used the fallback BAD_REQUEST code.
  S6 now emits the appropriate authentication/permission codes in its existing
  error/request-ID envelope, retaining the shared Authentik policy.
- Partial-startup failures now close created geocoding, repository and registry
  resources. Missing registry credentials are detected before resource creation.

### Usability and accessibility

- Stop-name searches return all matches for explicit selection. Route search leads
  to deduplicated advertised stops. Address lookup returns candidates and requires
  a choice even when there is only one; it never guesses the user's intended stop.
- The page displays named routes/stops, arrival and departure times independently,
  published versus estimated basis, signed delays, structured cancellations/outages,
  qualitative occupancy and nullable passenger measurements.
- UTC API times display with the device timezone. Source observation, publisher
  update, service receipt and response evaluation times remain distinct.
- Simulated/historical data and partial/unavailable coverage are explicit. An empty
  optional dataset never implies on-time service, no disruptions or empty vehicles.
- Displayed freshness is reevaluated without background requests. A held live
  estimate older than 60 seconds falls back to its published time and labels the
  previous estimate outdated; no stored observation timestamp is rewritten.
- Native labeled controls, required location radios, keyboard activation, live
  loading status, error alerts, detail focus/return focus, readable empty states and
  a 390px viewport were checked in Chrome. Long text can wrap within result cards.
- Optional feed errors do not hide successful timetable results. Inputs/filters
  clear prior results when their meaning changes, and active requests disable controls.

### Cleanup and performance

- Existing coordinate search and new nearby search share the original Haversine,
  filtering/sorting/pagination code. A per-schedule stop-to-route index avoids
  rebuilding advertised route sets on every request.
- Synchronous catalog/arrival work runs in FastAPI's worker pool while liveness
  stays responsive. Location-cache operations stay on their owning event loop.
- Cache reads/writes have bounded contention waits; independent writer serialization
  prevents validating one live update against a concurrently replaced timetable.
- Source I/O remains in the background. No original business read performs a file,
  database or transit-provider lookup on the request path.
- Unit tests block unplanned public geocoding and use controlled transport instead
  of repeatedly building unused SSL contexts. Separate HTTP/Docker/browser processes
  still use genuine HTTP clients and shared signed-token verification.
- Query strings are redacted from S6 HTTPX/Uvicorn logs. The frontend handler uses
  bounded POST bodies, validates a narrow allowlist, checks origin, forwards the
  existing HTTP-only session JWT, disables caching and bounds upstream requests.
- Misleading anonymous-access/setup text and the missing shared-auth-document link
  are corrected in S6-owned documentation. No runtime dependency was added.

## Location search and API compatibility

No shared geocoder exists on main. S6 uses the same validated free Photon/OpenStreetMap
adapter pattern as S4 in a service-owned module; neither branch needs the other's
unmerged code at runtime. The [provider policy](https://github.com/komoot/photon#demo-server)
allows modest project use, can throttle heavy usage and offers no uptime guarantee.
Submit-only lookup, bounded caching, local throttling and short deadlines are
documented in [SEARCH.md](SEARCH.md), including settings, privacy and selection expiry.

The existing T008 paths, fields, filters, nullable event semantics, UTC output and
schedule fallback remain. The newer team Authentik migration on main protects
business reads; its shared OpenAPI already reflects that policy even though older
S6 Markdown still describes anonymous reads. Shared contracts/auth/gateway files
were not modified. New paths are documented as compatible S6-owned additions.

| Endpoint | Status |
|---|---|
| `GET /`, `/health`, `/ready` | Preserved public information/liveness/schedule-backed readiness |
| `GET /v1/transit/stops` | Preserved coordinate/radius/mode search; now includes unserved stops when appropriate |
| `GET /v1/transit/routes` | Preserved geographic route search and pagination |
| `GET /v1/transit/stops/{stop_id}/arrivals` | Preserved arrival/departure API; opaque slash IDs and receipt-time boundary corrected |
| `GET /v1/transit/delays` | Preserved positive known delays with route/stop filtering and honest coverage |
| `GET /v1/transit/disruptions` | Preserved typed alerts and explicit 503 when no trustworthy dataset exists |
| `GET /v1/transit/occupancy` | Preserved qualitative/numeric observations and nullable unknowns |
| `GET /v1/transit/stops/search` | New name/ID search with readable route metadata |
| `GET /v1/transit/routes/search` | New number/short-name/long-name/ID search |
| `GET /v1/transit/routes/{route_id}/stops` | New advertised-stop selection for a route |
| `GET /v1/transit/locations` | New bounded address/place candidate lookup |
| `GET /v1/transit/nearby` | New selected-location radius search; explicit distances and route details |
| Frontend `/services/transit-analytics` | New S6-only static page at the existing service URL |
| Frontend `POST /api/transit` | New S6-only validated session proxy; no arbitrary upstream URL or writes |

## Task status

| Task | Result |
|---|---|
| T054 | Arrivals/departures, independent null events, UTC/offsets, signed estimates, calendar/overnight behavior and honest schedule fallback verified |
| T055 | All measured arrival responses meet 1,500 ms under the documented local workloads |
| T056 | Positive delays and early/on-time cases verified; malformed/ambiguous updates cannot invent delays |
| T057 | Exactly 60 seconds remains fresh, older data is stale; missing/future/clock-rollback data cannot be fresh; UI ages held estimates |
| T058 | Disruptions, cancellations, outages and detours verified; unavailable alert coverage does not imply normal service |
| T059 | Valid schedules survive live/source/cache failures and restart; recovery preserves genuine receipt dates |
| T060 | Reported occupancy and unknown counts/percentages are explicit; invalid boolean/inconsistent values are rejected |
| T061 | The requested 50 concurrent target also matches T008; local arrival/mixed workloads pass the 1,500 ms arrival target |
| T062 | Existing geographic discovery plus name, route-to-stop and address discovery verified; no manual IDs/coordinates needed in the page |

These are implemented features and bounded local acceptance results, not a
production-scale or real-operator feed certification.

## Actual verification and commands

The initial S6 baseline was **124 passed**. Final suite: **192 passed, 1 warning
in 17.54 seconds**, exit 0: 68 additional cases. Coverage includes all original
endpoints/OpenAPI responses, validation, geographic/time boundaries, independent
events, source/cache corruption and recovery, UTC calendars, stale/simulated data,
authentication/permissions, name/address discovery and real 50-request HTTP load.
The warning is the existing Starlette/httpx deprecation.

| Check | Actual result |
|---|---|
| Complete S6 pytest suite | 192 passed; no failures or skips |
| Native HTTP discovery/outage/restart/recovery | Passed, including 50 cached nearby reads without public provider calls |
| Docker build/startup, SQLite schema, both snapshots | Passed with real S6 image and an isolated persistent volume |
| Registry registration/heartbeats/deregistration | Passed against the real registry and its PostgreSQL instance |
| Registry regression suite | 21 passed; existing deprecation warning |
| Real Next/Chrome workflow | 8 check groups passed, zero uncaught browser exceptions |
| Real public business-address lookup | Passed; First Canadian Place among 5 candidates, 799.435 ms; explicit selection required |
| Frontend lint | Exit 0, zero errors; one existing unrelated unused inputStyle warning |
| Next route type generation and TypeScript | Exit 0 |
| Frontend production build | Compilation/TypeScript pass; unchanged shared dynamic page blocks prerender |
| Root Compose plus S6-only overlay, config validation | Exit 0 with `.env.example`; no shared stack started |

Current worktree commands (PowerShell):

```powershell
Set-Location D:\CSprojects\Smart-City-Project-S6
$python = 'D:\CSprojects\Smart-City-Project\.venv\Scripts\python.exe'
& $python -m pytest -c services/transit-analytics/pytest.ini services/transit-analytics/tests -q --durations=5
& $python services/transit-analytics/tools/benchmark.py --spawn-local --output services/transit-analytics/refinement-performance.json
& $python services/transit-analytics/tools/verify_refinement.py --output services/transit-analytics/refinement-http.json
& $python services/transit-analytics/tools/verify_refinement.py --docker --output services/transit-analytics/refinement-docker.json
& $python services/transit-analytics/tools/verify_dashboard.py --output services/transit-analytics/refinement-dashboard.json
docker compose --env-file .env.example -f docker-compose.yml -f services/transit-analytics/compose.transit.yml config --quiet
Set-Location frontend
npm.cmd run lint
npx.cmd next typegen
npx.cmd tsc --noEmit
npm.cmd run build
```

The preserved `verify_compose.py` remains the team's already-configured Authentik/
gateway smoke check. New verification scripts create only their own disposable
stacks/processes, signed identities, source copies and data volumes. They do not
alter operator data, call other domain services or load public geocoders.
Browser checks include an explicitly controlled non-operator live-path input
and a client-clock advance to verify freshness aging; it is not a live feed claim.
OAuth login/account provisioning/refresh against deployed Authentik was not exercised.

### Measured performance

Windows/Python 3.11.9 client, 20 logical CPUs; one Uvicorn worker; 169 simulated daily
trips, 4 stops, 3 routes; cached historical observations, warm JWKS; 6 preflight
requests, 20 serial arrivals, three waves of 50 arrivals and three waves of 50 mixed
requests. Every successful preflight response matches the adopted shared OpenAPI.
The normal native benchmark uses the unchanged 5-second refresh default. The outage
drills deliberately use more frequent polling; these are different conditions,
not a controlled before/after speedup comparison.

| Arrival measurement | Native, 5 s refresh | Docker, 0.2 s refresh | Native stress, 0.1 s refresh |
|---|---:|---:|---:|
| 50 concurrent arrivals p95 | 291.307 ms | 308.399 ms | 1249.227 ms |
| 50 concurrent arrivals max | 334.042 ms | 338.954 ms | 1477.983 ms |
| Mixed-workload arrival max | 284.214 ms | 374.459 ms | 1348.042 ms |
| All arrival responses within 1,500 ms | Yes | Yes | Yes |
| HTTP errors/timeouts | 0 / 0 | 0 / 0 | 0 / 0 |

The normal native run measured 195 arrivals across all groups; all 195 met the
deadline. Each concurrent group reached 50 in-flight requests. The 0.1-second stress
run was close to the limit and must not be described as substantial spare capacity.
Native cached nearby discovery also completed 50 successful requests in 632.162 ms
total wave time with no public provider calls; wave duration is not per-request p95.

Evidence: [normal performance](refinement-performance.json), [native workflow/stress](refinement-http.json),
[Docker](refinement-docker.json), [browser](refinement-dashboard.json),
[frontend/build](refinement-frontend.json), [manual public geocoding](refinement-geocoding.json).

## Files changed and why

Paths are relative to this worktree. The only frontend changes are the three
S6-owned additions below; shared forms/layout/auth/config/pages remain unchanged.

| File | Purpose |
|---|---|
| `services/transit-analytics/app/database.py` | Retryable schema/connection setup and bounded optional-cache I/O |
| `services/transit-analytics/app/repository.py` | Publish valid snapshots despite cache failure, retry persistence with original dates, serialize writers, reject ambiguous loop updates |
| `services/transit-analytics/app/service.py` | Shared discovery/indexing, include unserved stops, complete serving-route metadata, receipt boundary, future/rollback safeguards |
| `services/transit-analytics/app/models.py` | Shared query base, meaningful labels, exception-only calendars and boolean measurement validation |
| `services/transit-analytics/app/routes.py` | Preserve API while using worker pool, opaque path IDs, request receipt and correct documented auth errors |
| `services/transit-analytics/app/main.py` | S6 geocoder/discovery lifecycle and partial-startup cleanup; public readiness off event loop |
| `services/transit-analytics/app/errors.py` | Correct auth error codes and redact query strings |
| `services/transit-analytics/app/locations.py` (new) | Validated bounded Photon lookup, truthful cached candidates, throttle/timeout/outage handling |
| `services/transit-analytics/app/discovery.py` (new) | Natural query and compatible stop-match/nearby response models |
| `services/transit-analytics/app/discovery_routes.py` (new) | Five authenticated additive discovery operations |
| `services/transit-analytics/tests/conftest.py` | Consistent receipt/evaluation clocks and isolated geocoding transport; subprocess verifiers retain real HTTP |
| `services/transit-analytics/tests/test_refinements.py` (new) | Cache, calendar, loop, opaque-ID, occupancy, time-boundary and concurrency regressions |
| `services/transit-analytics/tests/test_discovery.py` (new) | Natural names/routes, geographic distance, candidate selection, provider failures/cache/rate limits/privacy/auth |
| `services/transit-analytics/tests/test_auth.py` (new) | All business reads require identity; invalid claims, roles, permissions and signing-key outages |
| `services/transit-analytics/tools/benchmark.py` | Isolated environment injection and explicit refresh-cadence measurement metadata; existing defaults/workloads retained |
| `services/transit-analytics/tools/verify_refinement.py` (new) | Real native/Docker workflow, source-loss/restart recovery, registry regression and optional manual lookup |
| `services/transit-analytics/tools/verify_dashboard.py` (new) | Real Chrome/Next/session/keyboard/mobile/freshness/error verification using existing dependencies |
| `services/transit-analytics/compose.transit.yml` | Expose optional geocoder settings only in S6's existing overlay |
| `services/transit-analytics/.gitignore` (new) | Ignore optional local browser screenshots |
| `services/transit-analytics/AUTHENTICATION.md` (new) | Current team identity behavior, token/session setup and actual verification limits |
| `services/transit-analytics/SEARCH.md` (new) | Additive contract, geocoding policy/privacy/configuration and user-facing flow |
| `services/transit-analytics/README.md` | Correct auth/run/demo/test instructions and cache behavior |
| `services/transit-analytics/REFINEMENT.md` (new) | This review, complete inventory, measurements and remaining dependencies |
| `services/transit-analytics/refinement-performance.json` (new) | Actual normal five-second-refresh performance |
| `services/transit-analytics/refinement-http.json` (new) | Actual native workflow, aggressive-refresh timing and persistence outage/recovery |
| `services/transit-analytics/refinement-docker.json` (new) | Actual real-container/database/registry/performance results |
| `services/transit-analytics/refinement-dashboard.json` (new) | Actual browser/session/freshness/mobile/error checks |
| `services/transit-analytics/refinement-frontend.json` (new) | Lint/types/build evidence and unchanged shared-build blocker |
| `services/transit-analytics/refinement-geocoding.json` (new) | Actual single manual provider lookup, original points/timestamps/timing; subsequent wording correction noted |
| `frontend/src/app/services/transit-analytics/page.tsx` (new) | Service-owned static page at the existing transit link |
| `frontend/src/app/services/transit-analytics/TransitSearch.tsx` (new) | Accessible natural search, selection, schedules and honest reported updates |
| `frontend/src/app/api/transit/route.ts` (new) | Narrow same-origin, bounded, session-authenticated S6-only proxy |

## Run and demonstrate

[README.md](README.md) provides exact native and Docker startup commands and the
frontend command for this separate worktree. [AUTHENTICATION.md](AUTHENTICATION.md)
describes the existing team identity-provider prerequisite.

1. Start S6 on 8086 with its own data path and the team's JWT settings, then start
   the frontend on 3000 with `TRANSIT_API_URL=http://127.0.0.1:8086`.
2. Open `http://localhost:3000/services/transit-analytics` and use the existing sign-in.
3. Search `Central Station`; choose the stop, inspect independently scheduled
   arrival/departure times, select route 5 and refresh to view its reported updates.
4. Search route 5 and choose a served stop; use address mode to explicitly select
   a point, choose radius/mode, then view nearby stops without entering coordinates.
5. Observe simulation/staleness/partial coverage labels and unknown passenger counts.
   Use the isolated verifier to reproduce outages/restarts and the timed workload;
   do not remove real source files or operator datasets for a demo.

## Remaining concerns and scope boundaries

- **Shared production frontend build remains blocked.** The unchanged
  `/services/[serviceId]` page accesses runtime params outside Suspense with the
  existing cache-components configuration. Compilation/types pass; the S6 development
  page and handler pass browser tests. The same shared failure was reproduced on
  archived main during the earlier S4 review. This requires a separately coordinated
  shared fix; S6 does not take ownership of other service pages.
- Actual deployed Authentik login/refresh and new-path gateway routing were not
  verified. Signed-token enforcement and the real existing cookie helper were tested;
  the new dashboard connects directly to S6. No shared gateway rule changed.
- No authoritative operator, license, raw GTFS/Realtime parser, production occupancy
  provider or operator-local calendar/DST normalizer was selected. Inputs remain
  bounded upstream-normalized UTC datasets, with explicitly simulated demo files.
  Their current validity horizon ends at 2027-01-01T00:00:00Z; expiry is not silently
  extended. Real location lookup does not turn synthetic transit data into real data.
- Geocoding has public-provider availability/quota limits and per-process selection
  caches. Multi-replica use needs shared selection/quota design or suitable routing/
  provider infrastructure. Existing source data/cache remain instance-owned.
- Local tests use a small bounded timetable and warmed verification paths. Large
  operator catalogs, cold JWKS/OAuth/network delays and actual cloud scalability
  were not measured; the aggressive-refresh result has limited timing headroom.
- Existing Starlette/httpx and unrelated frontend lint warnings remain. No dependency
  churn, S4 changes, other-service refactoring or shared infrastructure redesign occurred.

## Git review and mandatory stop

The original S4 tree was fingerprinted before work. S6 uses a new worktree on the
existing transit branch, safely fast-forwarded from its merged implementation to
fetched main `0ed204a`. Local main already matched origin/main and was not rewritten.
The branch's 4-commit ahead count is inherited main history, not refinement commits.
All refinement changes remain unstaged/uncommitted. No teammate branch was changed.

Review with `git -C D:\CSprojects\Smart-City-Project-S6 status --short --branch`,
`git diff --stat`, `git diff --check`, and `git ls-files --others --exclude-standard`.
Ordinary diff omits new untracked files; this inventory includes them. There are
32 changed/new files: 11 modified tracked files (+283/-117) and 21 new files.
Only S6 and the
three service-owned frontend files are in scope. The index is empty. All 30 original
S4 changed/new files still match their saved SHA-256 fingerprints byte for byte;
the original branch and changed-file set are unchanged. S1, S2, T009, shared
contracts/authentication, root Compose and other teammates' files are untouched.

Stop for the user's S6 review and approval. Do not commit, push, merge, publish a PR,
change S4 or start another phase automatically.
