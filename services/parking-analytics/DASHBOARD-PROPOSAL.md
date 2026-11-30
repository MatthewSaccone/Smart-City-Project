# S4-only dashboard refinement proposal

The initial S4 backend proposal passed 27 focused tests for addresses, explicit
candidate selection, nearby parking, rates/details reuse, validation, geocoder
outages, caching, rate limiting and Authentik protection.
The final test results and additional coverage are recorded in REFINEMENT.md.

The existing dashboard is a shared dynamic service page and generic request form.
It requires south/north/west/east coordinates, defaults to London while the S4 demo
catalog is in Toronto, and displays raw JSON. A complete end-user fix needs a
parking-specific screen in the frontend. No shared frontend files have been changed.

## Approved implementation

The user explicitly approved these S4-owned frontend additions on November 25,
2026, including their integration with the existing dashboard. This approval
does not authorize changes to other service pages or Phase 2 / S6 work.

Add only these S4-owned frontend files:

1. `frontend/src/app/services/parking-analytics/page.tsx`: a dedicated page for the
   existing parking URL. Next.js's static route takes precedence for S4 only;
   the shared dynamic service page remains intact for every other service.
2. `frontend/src/app/services/parking-analytics/ParkingSearch.tsx`: an accessible
   client form with an address field, explicit location choices, distance radius,
   loading/error/empty states, parking result cards and a facility-details panel.
   It shows CAD units, original update times, estimated/unknown occupancy and
   simulated/stale/cached status in text. No coordinates or access tokens need to
   be entered by the user. The free geocoding provider is credited and disclosed.
3. `frontend/src/app/api/parking/route.ts`: a narrowly allowlisted S4-only handler
   for location search, nearby parking and details. Reuse the existing Authentik
   cookie/session helper, same-origin check and bearer forwarding. A server-side
   `PARKING_API_URL` allows deployment configuration without changing other services.

The existing shared form, dynamic page, auth library, layout, other service pages,
gateway and infrastructure remain unchanged. Browser verification uses
an isolated Next server, signed test identity, S4 server and mock geocoder; no
shared deployment or public geocoding API would receive test load.

This approval concerns S4's frontend integration only. S6 implementation awaits
the separate mandatory Phase 1 review and explicit approval.
