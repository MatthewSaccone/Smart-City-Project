# S4 refinement review — November 25, 2026

> Historical Phase 1 snapshot at `0ed204a`. For the combined latest-main review,
> additional cache/replica fixes and current test/build results, see
> [S4/S6 PR readiness](../../docs/reviews/s4-s6-pr-readiness.md).

Phase 1 only. Work is based on main `0ed204a` (the team's Authentik migration),
on `parking-analytics-aaliyan`. S6 implementation, tests and configuration have
not been changed. No commit, push, merge or pull request has been created.
The user separately approved the three S4-owned frontend additions described in
[DASHBOARD-PROPOSAL.md](DASHBOARD-PROPOSAL.md). That approval does not start Phase 2.

## Findings and implemented changes

### Bugs fixed

- Incoming occupancy aggregates could provide congestion inconsistent with their
  counts and capacity. The same ratio classification used by the estimator now
  validates source aggregates; rejected updates retain the last valid snapshot.
- An unchanged occupancy revision was not revalidated after a catalog-capacity
  change. Reconciliation now revalidates it, keeps invalid counts unavailable,
  and restores the original receipt time when a valid catalog rollback allows it.
- Empty tariffs could look like live known pricing. Empty rates/fees now produce
  unavailable pricing with null amounts/currency/source times, preserving the
  existing missing-pricing contract rather than suggesting free parking.
- A source's explicitly unknown occupancy lost its genuine receipt/source metadata.
  That metadata is retained while counts and current availability remain unknown.
- Descending name sorts reversed facility-ID ties. ID ties now remain deterministic
  and ascending for both sort directions.
- Blank display labels were accepted; whitespace-only facility/rate/fee labels now
  fail validation. Unsupported HTTP methods now use `METHOD_NOT_ALLOWED` in the
  normal error envelope rather than `BAD_REQUEST`.
- Partial startup failures could skip resource cleanup. Lifespan cleanup now covers
  initialization failures and independently closes the location client, ingestion
  worker and registry client. Registry credentials are checked before those resources.
- New geocoding responses are bounded, validated and timed out. Malformed nested
  features, non-point/invalid coordinates and provider failures become sanitized
  upstream errors instead of an unhandled exception or an invented location.

### Usability and accessibility

- The shared starter screen asked for four bounding coordinates, defaulted to London
  despite Toronto parking fixtures, and displayed raw JSON. The approved S4-only
  page now accepts an address/place/postal code, requires an explicit match, offers
  radius/status/availability/sort controls, and displays parking cards and full details.
- `100 King Street W, Toronto, ON` was verified once against the real Photon API;
  it resolved to First Canadian Place and several candidates in **644.218 ms**.
  This was one provider smoke check, not an external load test or uptime guarantee.
- Invalid/incomplete/no-match/ambiguous addresses, expired selections, empty parking
  results, provider errors and sign-in errors have practical messages. Changing an
  address, candidate or filter clears old results. Requests disable controls while busy.
- Native labeled fields/radios, required selection, live status, error alerts,
  visible keyboard focus, focus into details and return to the opening button are
  supported. A real Chrome run checked a 390px viewport without horizontal overflow.
- CAD hourly/daily/entry units and separate extra fees/tax status are visible.
  Observation time, price-source update time and service receipt time are distinct.
  Simulated/outdated/cached/unavailable statuses use text, and no historical estimate
  is presented as current parking availability. Missing provider times stay unknown.

### Cleanup and performance work

- Both rectangular and radius searches reuse one service filtering/sorting/pagination
  path, existing detail models and the original Haversine calculation.
- Nearby searches run in FastAPI's worker pool while candidate-cache access stays
  on its event loop. A deliberately paused search does not block health checks or
  cached location lookups.
- Congestion classification is shared by estimation and source validation.
- Occupancy lookups use an index per installed snapshot, avoiding a repeated full
  aggregate scan for every facility in a search.
- Optional SQLite writes no longer hold the in-memory read lock; a focused test
  proves reads finish while a persistence writer is deliberately blocked. SQLite
  connection contention deadlines are consistently one second. No measured speedup
  percentage is claimed: there was no controlled before/after benchmark experiment.
- Submitted geocoding query strings are redacted from S4 HTTPX/Uvicorn logs.
  The new frontend handler bounds input, validates a small action allowlist, rejects
  other origins, forwards the existing HTTP-only session token and never exposes it.
- S4 documentation now describes Authentik rather than linking only to a missing
  shared migration document. The existing deployment-verification wrappers are
  preserved, with their current behavior documented accurately.

## Address resolution and compatibility

There was no reusable geocoding service in the repository. Submit-only lookup uses
the free no-key Photon/OpenStreetMap provider with attribution, one active request,
a 1.1-second cache-miss interval, bounded cache, 1.5-second deadline, cooldown and no
automatic retries. A user must select a returned point; the service then searches
its own catalog within a straight-line radius. The public provider does not supply
parking occupancy or tariffs. Full behavior, policy, privacy, configuration and
request/response examples are in [LOCATION-SEARCH.md](LOCATION-SEARCH.md).

The agreed T008 paths, schemas and filters are preserved. Contract Markdown and
shared gateway configuration are unchanged. The new operations are documented as
additive S4 extensions; teams can adopt them without changing coordinate clients.
Authentication follows the newer team-wide Authentik commit already on main.

| Operation | Result / compatibility |
|---|---|
| `GET /` | Existing public service information |
| `GET /health` | Existing public process health |
| `GET /ready` | Existing public usable-catalog readiness; empty required catalog gives 503 |
| `GET /v1/parking/facilities` | Existing authenticated bounding-box search; original schema/query names |
| `GET /v1/parking/facilities/{facility_id}` | Existing authenticated pricing/occupancy detail; 422 invalid ID, 404 missing ID |
| `POST /v1/parking/occupancy/estimate` | Existing machine-only stateless estimator with `parking:estimate`; original body/result |
| `GET /v1/parking/ingestion/status` | Existing authenticated source/refresh/cache diagnostics |
| `GET /v1/parking/locations?query=...` | New authenticated candidate lookup with explicit selection, cache and attribution |
| `GET /v1/parking/nearby?location_id=...` | New authenticated radius search; existing result plus location/radius/distance/attribution |
| Frontend `POST /api/parking` | New S4-only same-origin session handler for lookup/search/detail; no arbitrary URL or estimator access |
| Frontend `/services/parking-analytics` | New S4-only static page; other dynamic service pages are unchanged |

## Task status

| Task | Phase 1 result |
|---|---|
| T039 | Existing geographic search preserved; address selection, radius accuracy, filters, sorting and pagination verified |
| T040 | Local measured facility reads meet 2,000 ms under the bounded documented workload |
| T041 | Existing dwell/geofence/unique-subject estimator preserved and regression tested; source congestion consistency tightened |
| T042 | UTC timestamps and separate freshness rules preserved; original source/receipt times visible in API and UI |
| T043 | Selected-facility rates/fees/occupancy and validation verified through API and browser |
| T044 | Approved contract target is 25 simultaneous estimators plus facility reads, not an invented estimator deadline; locally verified |
| T045 | Occupancy/provider errors, stale/unknown states and persisted PostgreSQL-outage/restart fallback verified |

These are implemented features and local acceptance results, not production
capacity certification or a claim of complete real parking-data coverage.

## Verification and actual measurements

Run from the repository root unless marked otherwise:

```powershell
.\.venv\Scripts\python.exe -m pytest -c services/parking-analytics/pytest.ini services/parking-analytics/tests -q --durations=5
.\.venv\Scripts\python.exe services/parking-analytics/tools/verify_refinement.py --output services/parking-analytics/refinement-http.json
.\.venv\Scripts\python.exe services/parking-analytics/tools/verify_refinement.py --docker --output services/parking-analytics/refinement-docker.json
.\.venv\Scripts\python.exe services/parking-analytics/tools/verify_dashboard.py --output services/parking-analytics/refinement-dashboard.json
# A single optional real provider request, never a load test:
.\.venv\Scripts\python.exe services/parking-analytics/tools/verify_refinement.py --live-geocode --output services/parking-analytics/refinement-geocoding.json
Set-Location frontend
npm.cmd run lint
npx.cmd next typegen
npx.cmd tsc --noEmit
npm.cmd run build
```

The backend suite covers all original S4 endpoints and new lookup/radius paths,
the estimator, malformed requests, unknown IDs, empty searches, independent
timestamps/freshness boundaries, source outages, retention/recovery, validation,
contracts, JWT failures/permissions, log redaction, performance and concurrency.
Final S4 suite: **172 passed, 1 warning in 133.05 seconds**, exit 0. The warning
is the existing Starlette/httpx deprecation. This is 45 additional cases over
the initial 127-test baseline. The final suite includes the worker-pool/health
concurrency regression as well as the original real-HTTP performance test.

| Check | Actual result |
|---|---|
| S4 pytest command above | 172 passed; no failures or skips |
| Native HTTP workflow, provider outage/cache and benchmark | Passed; signed test identity and real HTTP |
| Docker workflow/database restart/recovery/heartbeats | Passed; isolated real PostgreSQL and service images |
| PostgreSQL-backed registry regression inside isolated Docker project | 21 passed; existing deprecation warning |
| Real Chrome/Next dashboard | 8 check groups passed, zero uncaught browser exceptions; controlled provider and signed cookie |
| One real Photon request | Passed, 644.218 ms; multiple candidates require selection |
| Frontend lint | Exit 0; zero errors, one existing unused `inputStyle` warning on S2's page |
| Frontend `npx next typegen` and `npx tsc --noEmit` | Exit 0; route globals generated for a fresh checkout |
| Frontend production build | Compilation/types pass; shared dynamic page fails prerender, also reproduced on main snapshot |
| Root Compose plus S4 cache/database overlays, config only | Exit 0 using `.env.example` and a temporary S4 password placeholder |
| `git diff --check`, untracked whitespace and changed-path allowlist | Passed |

The HTTP tools run genuine Uvicorn requests and verify the complete search/detail
workflow with deterministic data. The Docker tool builds the actual S4 and registry
images, creates separate real PostgreSQL databases, verifies startup schema before
seeding, readiness and registry heartbeats, measures load, stops S4's database,
restarts S4, compares retained facility/pricing/occupancy/timestamps, reconnects,
and runs the registry's 21 existing tests. It removes only its unique test stack.
The browser tool runs actual Next and Chrome, genuine signed JWT validation and
an HTTP-only cookie. These tests use a temporary RSA/JWKS authority and controlled
geocoding fixture, **not** a deployed Authentik login. No public geocoder receives load.

Evidence: [HTTP](refinement-http.json), [Docker](refinement-docker.json),
[browser](refinement-dashboard.json), [live lookup](refinement-geocoding.json),
[frontend/baseline build](refinement-frontend.json).

Performance setup: Windows client, Python 3.11.9, 20 logical CPUs; local Uvicorn or
Docker S4 (Python 3.12), 3 simulated facilities; 1,000 observations per estimate;
3 warmup rounds, 3 measured rounds; 25 simultaneous estimators plus 5 read clients;
75 measured estimations and 15 measurements per mixed read operation. Timings are
end-to-end client HTTP measurements; JWKS/operations are warmed before the benchmark.
The latest native run overlapped the backend regression suite on the same host.
The final Docker run followed that suite. These are not controlled before/after comparisons.

| Measurement | Native HTTP | Docker HTTP |
|---|---:|---:|
| Populated search p95/max under estimation | 1095.468 ms | 455.809 ms |
| Empty search max under estimation | 428.607 ms | 168.758 ms |
| Facility detail max under estimation | 57.569 ms | 48.444 ms |
| Estimation p95 / max | 1238.958 / 1297.024 ms | 541.583 / 563.864 ms |
| Peak in-flight estimations | 25 | 25 |
| Errors | 0 | 0 |
| Facility-read 2,000 ms / concurrent workload checks | Pass | Pass |

Native cached nearby lookup also completed a 25-request concurrent wave with 25
successful responses in 241.997 ms total wave time and zero public provider calls.
That number is a wave duration, not per-request p95. All reported performance is
local; it does not certify cold signing-key fetches, provider uptime, 10,000-sample
loads, large parking catalogs, distributed replicas or production scaling.

## Files changed

All paths below are relative to the repository. Files outside
`services/parking-analytics/` are exactly the three approved S4-owned frontend files.
No dependency or shared contract/auth/registry/root Compose change is included.

| File | Purpose |
|---|---|
| `services/parking-analytics/app/analytics.py` | Share congestion classification with aggregate validation |
| `services/parking-analytics/app/cache.py` | Consistent bounded SQLite contention deadlines |
| `services/parking-analytics/app/errors.py` | Correct 405 code; redact geocoding query logs |
| `services/parking-analytics/app/ingestion.py` | Revalidate retained revisions after catalog changes, honest empty pricing, persist outside read lock |
| `services/parking-analytics/app/main.py` | Initialize/close geocoder, include additive routes, cover partial-startup cleanup |
| `services/parking-analytics/app/models.py` | Reject blank facility/tariff labels |
| `services/parking-analytics/app/routes.py` | Reuse common search while preserving the original API |
| `services/parking-analytics/app/service.py` | Common search/radius path, stable sort, occupancy index/validation/unknown metadata, nonblocking persistence |
| `services/parking-analytics/app/locations.py` (new) | Bounded Photon adapter, validated location/nearby models, selection cache and policy behavior |
| `services/parking-analytics/app/location_routes.py` (new) | Authenticated additive lookup and nearby routes; offload synchronous search from the event loop |
| `services/parking-analytics/tests/test_locations.py` (new) | Lookup, ambiguity, geographic accuracy, filters/pagination, input/provider errors, cache/throttle/auth/privacy |
| `services/parking-analytics/tests/test_refinements.py` (new) | Regression tests for discovered correctness, persistence, sorting and error bugs |
| `services/parking-analytics/tools/benchmark.py` | Optional isolated environment injection; original benchmark/defaults preserved |
| `services/parking-analytics/tools/verify_refinement.py` (new) | Reproducible native/Docker workflow, real database outage, registry regression and single live lookup |
| `services/parking-analytics/tools/verify_dashboard.py` (new) | Isolated real Chrome/Next test with existing dependencies; no browser-library install |
| `services/parking-analytics/compose.parking.yml` | Expose three geocoder settings only in the existing S4-owned overlay |
| `services/parking-analytics/.gitignore` (new) | Ignore optional local verification screenshots |
| `services/parking-analytics/AUTHENTICATION.md` | Replace missing-document-only link with current S4 Authentik rules and commands |
| `services/parking-analytics/README.md` | Updated running/demo/test instructions and correct verification-tool behavior |
| `services/parking-analytics/LOCATION-SEARCH.md` (new) | Additive API, provider policy/privacy, limitations and configuration |
| `services/parking-analytics/DASHBOARD-PROPOSAL.md` (new) | Concrete approved frontend scope and Phase 2 boundary |
| `services/parking-analytics/REFINEMENT.md` (new) | This full review and per-file inventory |
| `services/parking-analytics/refinement-http.json` (new) | Actual native HTTP/outage/concurrency results |
| `services/parking-analytics/refinement-docker.json` (new) | Actual Docker/PostgreSQL/registry/performance results |
| `services/parking-analytics/refinement-dashboard.json` (new) | Actual browser/session/keyboard/mobile/error checks |
| `services/parking-analytics/refinement-geocoding.json` (new) | Single actual public Photon lookup and original resolution times |
| `services/parking-analytics/refinement-frontend.json` (new) | Lint/type/build results and reproduction of the shared baseline failure |
| `frontend/src/app/services/parking-analytics/page.tsx` (new) | S4-specific server page and metadata at the existing URL |
| `frontend/src/app/services/parking-analytics/ParkingSearch.tsx` (new) | Accessible address selection, filters, results, prices and detail panel |
| `frontend/src/app/api/parking/route.ts` (new) | Narrow server-side cookie/JWT proxy with validation, origin/body/time limits and no-store |

## Remaining issues and boundaries

1. **Shared production frontend build is blocked.** Compilation and TypeScript
   pass, then unchanged `/services/[serviceId]` accesses dynamic params outside
   Suspense under the existing cache-components configuration. The same failure was
   reproduced from an isolated archive of main `0ed204a` without S4 additions;
   only that temporary copy's module-resolution root was adjusted for its dependency
   junction. The real shared page/config/layout were not changed. The S4 development
   page and its API pass browser tests. Team coordination is needed for a shared fix.
2. The team's Authentik provider/application/accounts and actual OAuth login/refresh
   were not exercised. JWT verification and the existing HTTP-only cookie forwarding
   were tested with real temporary signatures/keys. Normal dashboard use still needs
   the configured team identity provider and matching callback/origin.
3. Parking fixtures/rates/occupancy are simulated and have limited Toronto coverage.
   No real occupancy/fee provider has been selected. Real location resolution does
   not make the parking data live. Provider price-update timestamps remain unknown.
4. Public Photon can be unavailable or throttle. Existing selections/cache work
   until expiry; a new unresolved destination needs the provider. Keep one worker
   for the public-demo defaults; distributed usage needs shared selection/quota design
   or an appropriate self-hosted/provider arrangement.
5. Existing Starlette/httpx deprecation and unrelated S2 `inputStyle` lint warnings
   remain. No dependency churn or unrelated cleanup was introduced.
6. New lookup paths are direct S4 operations and the dashboard talks directly to S4.
   No shared gateway rule was added or asserted tested for these extensions.

## Git review and next step

Local main and this branch were safely fast-forwarded to fetched main `0ed204a`
before coding. The parking branch already existed and was reused. Its tracking
branch is older, so the existing ahead count includes inherited merged-main history;
it does not mean this refinement has been committed. All refinement changes remain
unstaged/uncommitted for review. Teammate branches, Matthew's S1, S2, T009, registry,
shared authentication, shared contracts and S6 remain untouched by this diff.

Review with `git status --short --branch`, `git diff --stat`, `git diff --check`
and `git ls-files --others --exclude-standard`; ordinary `git diff` does not include
the new untracked files. Local screenshots/logs are ignored. No PR or push is implied.

Final scope: **30 files** — 12 existing files modified and 18 new files. Three
new files are in S4-owned frontend paths; all other changes are under S4. The
tracked diff is **282 insertions / 97 deletions**; new files are also part of
the review even though ordinary `git diff --stat` omits them. The branch is
30 commits ahead of its old remote tracking branch, entirely inherited from the
fast-forward to main. There are no new refinement commits; main remains `0ed204a`.

Stop at this Phase 1 checkpoint. Ask the user to review S4 and explicitly authorize
S6; do not begin Phase 2 based on test success or the dashboard-only approval.
