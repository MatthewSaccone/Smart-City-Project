# S4 location search: compatible additions

The [adopted T008 S4 contract](../../docs/api/contracts/S4-Parking-Analytics.md)
remains unchanged. These new, service-owned v1 operations supplement its
coordinate-based facility search; consumers can adopt them independently.
No existing path, response field, pricing unit or filter is removed. The latest
team Authentik migration protects all business endpoints, including these two.

## Workflow and API

1. `GET /v1/parking/locations?query=100%20King%20Street%20W%2C%20Toronto%2C%20ON`
   submits a destination, then returns up to five possible points.
2. A user explicitly selects a candidate. Even one candidate is not an automatic
   choice; city/street/landmark matches may be approximate. The provider is a
   location resolver, not proof that an address exists or that parking is there.
3. `GET /v1/parking/nearby?latitude=<chosen-latitude>&longitude=<chosen-longitude>&radius_m=1000` searches the
   existing S4 catalog using Haversine distance from that point. It does not fetch
   parking facilities from OpenStreetMap or invent parking in unsupported areas.
4. Use the existing `GET /v1/parking/facilities/{facility_id}` for complete rates,
   fees and occupancy. The same calculations/fallback apply to both searches.

All requests require the same read JWT as other S4 reads. Unsupported/repeated
query fields are rejected. Errors retain the S4 `error` envelope and `X-Request-ID`.

### Location result

```json
{
  "items": [{
    "location_id": "loc_0123456789abcdef01234567",
    "label": "Example address, Toronto, Ontario, Canada",
    "latitude": 43.6485,
    "longitude": -79.3818,
    "match_type": "address",
    "source": "photon_openstreetmap",
    "resolved_at": "2026-11-25T17:00:00Z"
  }],
  "requires_selection": true,
  "cached": false,
  "message": "Choose the matching location before searching for parking.",
  "attribution": "Location data © OpenStreetMap contributors (ODbL), geocoding by Photon/komoot"
}
```

This is an illustrative fixture, not a live lookup. `resolved_at` in an actual
response is the real lookup time and stays unchanged on cache hits; it is not a
provider database update time. IDs identify cached candidates, not stable global
addresses. `match_type` is `address`, `street` or `place`; it is not a confidence score.

Queries use 3–200 characters and at least one letter, normalize Unicode and
whitespace, and reject controls. Incomplete inputs are not filled in with a
guessed city. Ambiguity is returned for selection. A valid lookup with no match
returns 200, `items: []`, `requires_selection: false` and helpful text. Invalid
input gives 422. Malformed/upstream failures give 502; a 1.5-second provider
timeout gives 504. Busy local lookups give 429 with `Retry-After`; provider
429/503 gives 503 with a 30-second cooldown. No credentials or internal exceptions
appear in these errors.

### Nearby result

`/nearby` takes either a cached `location_id` or a finite latitude/longitude pair
within geographic bounds, plus `radius_m` 50–5000 (default 1000),
optional `facility_status` / `availability_status`, `sort_by=distance_m|name|facility_id`
(default distance), `sort_order=asc|desc`, `limit=1..100` (default 25), `offset>=0`.
It returns the existing search response plus `location`, `radius_m`, attribution
and each item's straight-line `distance_m` rounded to three decimals. Filtering
and stable ID tie-breaking precede pagination. The radius comparison uses full
precision. Empty results return 200 with an empty list and normal pagination.

The dashboard passes the coordinates of the point the user explicitly selected,
so the next request can reach another service replica without losing the choice.
It can also reuse the existing Smart City map selection without another lookup.
The response identifies these as `location.source: user_selected_coordinates`,
with null `location_id` and `resolved_at`; it does not invent provider metadata.
The label/real lookup time remain in the page's original selected candidate.
Partial, nonfinite, out-of-range or conflicting ID/coordinate inputs return 422.

Existing ID-based calls remain compatible. An unknown/expired ID returns 404 with
instructions to repeat the address search. IDs remain process-local and are lost
on restart/eviction; direct callers behind a load balancer should use coordinates.
Provider throttling/caches are still per process; public geocoding at larger scale
needs an appropriate provider/quota arrangement. Cloud scalability is not certified.

PowerShell example, using `$headers` from [AUTHENTICATION.md](AUTHENTICATION.md):

```powershell
$query = [uri]::EscapeDataString('100 King Street W, Toronto, ON')
$matches = Invoke-RestMethod "http://localhost:8084/v1/parking/locations?query=$query" -Headers $headers
$matches.items | Format-Table location_id,label,match_type
# Choose the matching candidate from the displayed list; do not blindly take index zero.
$selection = Read-Host 'Paste the location_id you selected'
$parking = Invoke-RestMethod "http://localhost:8084/v1/parking/nearby?location_id=$selection&radius_m=1000" -Headers $headers
$parking.items | Select-Object facility_id,name,distance_m,availability_status
# Choose one returned facility ID to retrieve all rates.
$facilityId = Read-Host 'Paste the selected facility_id'
Invoke-RestMethod "http://localhost:8084/v1/parking/facilities/$facilityId" -Headers $headers | ConvertTo-Json -Depth 8
```

## Provider, policy and privacy

No reusable geocoder was present in the existing services or dashboard. This
implementation uses the free, no-key [Photon demo API](https://github.com/komoot/photon#demo-server)
and its [documented GeoJSON API](https://github.com/komoot/photon/blob/master/docs/api-v1.md).
The public demo permits reasonable project use and can throttle or ban heavy
usage; it has no uptime guarantee. This is a modest, manually submitted demo,
not a public production-geocoding capacity claim.

- Submit-only lookup; no keystroke autocomplete, background search or public load tests.
- At most one active provider call and at least 1.1 seconds between cache misses per
  process; no queue or automatic retry; explicit identifying User-Agent.
- Up to 128 query entries / 640 selected candidates in memory. Positive cache 1 hour
  by default; empty results 60 seconds; monotonic expiry. Query cache keys are hashes.
- A cached lookup/selection remains useful during provider outages until expiry.
  New unresolved destinations cannot be searched during a total geocoder outage.
  Existing coordinate search and known facility details remain usable independently.
- Occupancy/price fallback is separate and keeps the existing metadata and source times.
- Displayed OpenStreetMap/Photon attribution is retained. The UI explains that
  submitting transmits the destination to the provider. S4's HTTPX and Uvicorn
  logs redact location query strings; raw addresses are not written to S4's
  SQLite/PostgreSQL cache. The Next handler uses a small POST body to avoid putting
  destinations into the browser URL. Upstream network/proxy operators may still
  see provider requests; this is not a confidentiality guarantee.

Use your own Photon endpoint and quota arrangement before scaling beyond this
demonstration. Settings (also exposed by the S4-only Compose overlay):

| Setting | Default | Accepted values |
|---|---|---|
| `PARKING_GEOCODE_URL` | `https://photon.komoot.io/api/` | HTTPS or localhost HTTP; no credentials/query/fragment |
| `PARKING_GEOCODE_TIMEOUT_SECONDS` | 1.5 | 0.1–1.5 seconds overall provider lookup |
| `PARKING_GEOCODE_CACHE_SECONDS` | 3600 | 60–86400 seconds |
| `PARKING_API_URL` (frontend server only) | `http://localhost:8084` | Trusted S4 base origin reachable from Next |

No new dependency, paid plan, key or shared infrastructure is required. Geocoding
latency is separately measured: it is an external operation, while T040's existing
2,000 ms facility reads remain entirely in memory. No external-provider uptime,
cold JWKS retrieval or production latency guarantee is inferred from local results.

## S4-only dashboard

The approved static page `/services/parking-analytics` takes precedence for S4
over the shared dynamic page. Its own `/api/parking` POST handler allowlists
`locations`, `nearby`, `details`, validates IDs/options, bounds request bodies to
4096 bytes, rejects other origins, forwards the existing session JWT, applies a
five-second upstream timeout and disables caching. It cannot accept caller-supplied
upstream URLs or run occupancy estimation. Existing shared auth/layout/forms and
other services' routes are untouched.

Native radio choices and required selection support keyboard use; labels, live
status, error alerts, disabled loading controls, empty states, detail focus/return
focus and a responsive layout are checked in a real browser. CAD prices retain
hour/day/entry units and separate fees/tax metadata. Observation times, original
price-update times and service receipt times are distinct. Missing provider
timestamps and current availability stay unknown; simulations never become live
measurements. The page is a search/view tool, not a reservation or final price quote.
