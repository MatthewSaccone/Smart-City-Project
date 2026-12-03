# S7 Gasoline Price Analytics

## Current real-data mode

Real-data mode adds TomTom station search, regional French price observations and OilAPI delayed station/country prices. Keep OilAPI quota at or below the configured free-plan limit; local user reports and imported catalogue records remain separate. See [data setup](../../docs/REAL-DATA-SETUP.md).

For whole-platform startup, see the [root README](../../README.md). The detailed task-era material below is retained for service development and coursework traceability.


FastAPI service implementing geographic station search, station detail, price comparison
and authenticated user reports. See [API contract](../../docs/api/contracts/S7-Gasoline-Analytics.md).

All domain routes use the existing Authentik bearer-token policy; operational probes are public.
A regular authenticated user may submit a report, and service identities require `s7:write`.
No client-supplied owner is trusted or publicly disclosed. Reports store integer milli-CAD and
UTC timestamps; report creation and idempotency commit in one transaction.

`S7_DATABASE_PATH` selects a durable SQLite file. `S7_CATALOG_FILE` optionally imports an
operator-supplied JSON catalogue at startup. Its format is demonstrated by `catalogue/DEMO_ONLY.json`.
The demo catalogue contains **synthetic stations and no actual prices**. The catalogue source
is included in search results. A fresh database without a catalogue is not ready. Use separate
demo and real databases; different catalogue sources cannot silently merge. Import a real
licensed catalogue with `python -m app.import_catalogue /path/to/catalogue.json`.
Do not scale across hosts with SQLite; the GKE deployment has a single replica and PVC.

- `GET /v1/gas-stations?latitude=43.0096&longitude=-81.2737&radius_m=2500`
- `GET /v1/gas-stations/{station_id}`
- `GET /v1/gas-prices/comparisons?latitude=43.0096&longitude=-81.2737&radius_m=2500&fuel_type=regular_87`
- `POST /v1/gas-stations/{station_id}/price-reports`: `Idempotency-Key` header (8–128 safe characters), JSON `{"fuel_type":"regular_87","price_per_litre":1.659,"currency":"CAD"}`.

Example prices are illustrative; user reports are unverified, not live feeds.
Use the dashboard or Swagger gateway for registry-routed business calls.
`/auth/check` remains as a protected diagnostic. `/ready` requires a writable
catalogue and available trusted signing keys. Run `python -m pytest -q tests` with
`PYTHONPATH` set to the parent `services` directory. See the
[operator runbook](../../docs/Remaining-Implementation-Runbook.md) for deployment.
