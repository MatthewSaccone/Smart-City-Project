# S6 natural search and compatible API additions

These service-owned extensions supplement the six adopted T008 operations.
Existing coordinate paths, response fields, filters, schedule semantics and
shared OpenAPI files are preserved. All business reads follow the newer team's
Authentik policy described in [AUTHENTICATION.md](AUTHENTICATION.md).

## Finding a stop without IDs or coordinates

| New GET operation | Purpose / result |
|---|---|
| `/v1/transit/stops/search?query=Central` | Case-insensitive stop/station-name or ID substring; timetable-backed stop matches |
| `/v1/transit/routes/search?query=5` | Route number, short/long name or ID substring; timetable-backed route matches |
| `/v1/transit/routes/{route_id}/stops` | Deduplicated advertised stops for the chosen route; 404 for an unknown route |
| `/v1/transit/locations?query=...` | Submit an address/place/postal code and explicitly select a returned point |
| `/v1/transit/nearby?location_id=...&radius_m=1500` | Reuse geographic stop search around the selected point |
| `/v1/transit/nearby?latitude=...&longitude=...&radius_m=1500` | Equivalent radius query using the selected point; independent of replica-local candidate IDs |

Name queries accept 1–200 characters, normalize Unicode/whitespace/case, require
at least one letter or digit, and reject controls. Multiple matches are returned
for user selection, never guessed. Empty matches return 200 with an empty list.
Name queries accept `mode=bus|tram|train`, `sort_order`, `limit=1..100` (default 25)
and `offset>=0`. Stops sort by `name` (default) or `stop_id`; routes by `short_name`
(default) or `route_id`. Route-stop lists sort by `name` or `stop_id`; alphabetical
results do not imply travel order or direction. Unique-ID ties stay ascending.

Stop-match responses retain the standard scheduled collection metadata and add
human-readable `serving_routes`, modes and route IDs. `route_ids` and `modes`
describe matches for the selected mode; `serving_routes` includes every advertised
route at that stop so an unfiltered arrival board can identify all serving routes.
`distance_m` is null for name
or route-only searches because no user position is known. Geographic matches
contain real Haversine distances in metres. Stops with no advertised routes remain
discoverable when no mode is selected; their route/mode lists are empty, not invented.

Location lookup returns `items`, `requires_selection`, `cached`, `message` and
OpenStreetMap/Photon attribution. Each candidate has a process-local `location_id`,
label, latitude, longitude, `match_type`, source and real `resolved_at`. Even one
candidate requires explicit selection. Street/city/landmark centres can be approximate.
Cached matches retain their original lookup time, which is not a provider-update time.
The service searches its own transit catalog; it does not acquire stops from geocoding.

Nearby search accepts `radius_m` in `(0,20000]` (default 1000), mode,
`sort_by=distance_m|name`, sort order and pagination. It returns scheduled stop
matches plus the selected location, radius and attribution. Radius comparisons
use full precision, displayed distances are rounded to three decimals, and no
walking distance or journey-planning claim is made.

Unknown or expired selections return 404 with instructions to search again.
Unsupported/repeated query fields and invalid input give 422 in S6's error envelope.
Name and coordinate discovery work independently of the optional geocoder.

Nearby accepts either an ID or both finite, geographically bounded coordinates;
partial pairs and conflicting forms give 422. The dashboard uses the coordinates
of the explicitly chosen address/map point, retaining its original label and lookup
time locally. Its nearby response identifies the centre as
`user_selected_coordinates`, with null ID/lookup time; it does not claim to have
geocoded these coordinates. A separate replica can serve this query without another
provider call. The existing map selection can be reused with an explicit button.

## Provider policy and configuration

Latest main includes a frontend geocoder and map. This page can reuse that map's
selected coordinates through the existing location context, without modifying
shared components or issuing a second lookup. Independent S6 API lookup remains
available through the validated Photon adapter pattern in its own module; it has
no runtime dependency on unmerged S4 code.

The free, no-key [Photon demo API](https://github.com/komoot/photon#demo-server)
permits reasonable project usage; heavy usage may be throttled/banned, with no
availability guarantee. The parser follows its
[documented GeoJSON API](https://github.com/komoot/photon/blob/master/docs/api-v1.md).

- User-submitted requests only; no autocomplete, automatic retries or public load tests.
- One active lookup, at least 1.1 seconds between cache misses per process, an
  identifying User-Agent, a 1.5-second overall deadline and bounded response parsing.
- Up to 128 hashed query entries and 640 selected points; successful lookups cache
  for an hour by default, empty results for 60 seconds. Original dates are preserved.
- Local throttling returns 429 with Retry-After; provider 429/503 triggers a 30-second
  cooldown and 503. Other upstream errors/malformed data return 502; timeouts 504.
- Cached selections keep working during a geocoder outage until expiry. New
  unresolved destinations need the provider. Selection caches are process-local:
  restart/eviction loses ID-based selections. The dashboard's coordinate queries
  avoid that dependency; direct ID-based callers need routing affinity or a shared
  cache. Public-provider quotas still require coordination across replicas.
- Addresses are sent only on explicit submission. The page discloses the provider
  and attribution. Query strings are redacted from this service's HTTPX/Uvicorn
  logs; raw searches/addresses are not stored in transit SQLite. The frontend uses
  POST bodies instead of addresses in browser URLs. Upstream/proxy operators can
  still observe provider requests; no confidentiality guarantee is implied.

| Setting | Default | Meaning |
|---|---|---|
| `TRANSIT_GEOCODE_URL` | `https://photon.komoot.io/api/` | Compatible Photon endpoint; HTTPS or localhost HTTP, no credentials/query/fragment |
| `TRANSIT_GEOCODE_TIMEOUT_SECONDS` | 1.5 | 0.1–1.5 seconds overall lookup |
| `TRANSIT_GEOCODE_CACHE_SECONDS` | 3600 | 60–86400 seconds |
| `TRANSIT_API_URL` (Next server only) | `http://127.0.0.1:8086` | Trusted S6 origin reachable from frontend; no path prefix |

The existing S6-only Compose overlay exposes these geocoder settings. Use an
appropriate private/provider arrangement and shared quota before scaling public
usage. No paid dependency, API key, shared service or new library is introduced.

## Dashboard and data honesty

The S6-owned static `/services/transit-analytics` page replaces the old disabled
stop-ID form for this service only. Search by stop, route or address; explicitly
choose a stop; view schedules, reported delays, structured alerts and occupancy.
Filters use route names/numbers, modes, a radius, an optional local start time and
an arrival window. The existing six direct APIs remain available independently.

Native controls have associated labels; errors, loading and empty states use
clear text. Selection works with a keyboard, focus moves to the loaded board and
returns to the opening stop button, and a 390px layout is verified in Chrome.
Optional feed errors do not hide the loaded timetable. Unknown passenger numbers
remain unknown; partial coverage and historical simulations are visible.

Times include their timezone. Each arrival/departure independently says scheduled
or estimated. Feed/source/receipt/evaluation dates remain distinct. Displayed
updates are rechecked against the 60-second threshold without background network
calls; an aged live estimate falls back to its published time and labels the old
estimate as outdated. This changes no stored observation or provider timestamp.
The browser-to-dashboard request has a 20-second bound (including session refresh);
the handler's upstream request has a 5-second bound. T055's 1,500 ms target is measured
on the arrival API under its documented local conditions, not inferred for OAuth,
external geocoding, arbitrary internet links or cold deployments.
