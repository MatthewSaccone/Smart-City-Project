# Service result presentation

The shared service request form now renders the returned JSON through a presentation-only adapter (`frontend/src/lib/service-results.mjs`). No API routes, service discovery, authentication code, request parameters, or backend response schemas are changed.

| Service | Display |
| --- | --- |
| Live traffic | Route congestion, distance, estimated journey/delay, observations per segment |
| Traffic predictor | Forecast time and estimated congestion; historical day/hour patterns and observation counts |
| Construction and incidents | Report type, status, distance, report times, empty state |
| Parking | Facility, estimated availability, capacity, rate and freshness |
| Transit | Route, destination, arrival/departure times and scheduled versus estimated basis |
| Weather | Condition, temperature, feels-like, humidity, wind, precipitation and visibility |
| Gasoline | Station, address, distance, user-reported prices, comparison metrics and report acknowledgement |

The original response and serving instance remain accessible under Technical details. Missing values are shown as unavailable; valid zero values are retained. Times are displayed in America/Toronto (ET). Historical, simulated, stale and unverified data are labelled; an empty result does not establish that an area has no real incidents. Existing pagination is reported, not extended by this change. Unexpected response formats have a technical-details fallback.

## Verification

Run `node --test .\frontend\tests\*.test.mjs` from the repository root (or `node --test tests/*.test.mjs` in frontend). The result-presentation tests use representative API payloads, not live requests. Rebuild the frontend and check the seven service screens, including empty incident results and the technical details disclosure. No database or Authentik configuration changes are required.
