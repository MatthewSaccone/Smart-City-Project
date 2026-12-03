# Real-data configuration and provider coverage

Use this guide for the real-data Compose overlay. It supersedes the separate worldwide, regional and OilAPI patch notes. Missing data must remain unknown; a map location is not evidence of an available parking space or a current price. Use the [main README](../README.md) for startup and [CI/CD](CI-CD.md) for the cloud release process.

## Import the local datasets (Windows PowerShell)

```powershell
py -3 -m pip install tzdata
py -3 .\scripts\prepare_city_data.py --city toronto --download-ttc
```

The script imports OpenStreetMap parking and fuel locations plus the official static TTC GTFS timetable into `data/city/`. These files are not tracked in Git. To add London, pass `--city toronto --city london`; this does not import London transit or municipal restrictions. Avoid repeated Overpass requests; existing Overpass JSON can be supplied with `--osm-json PATH`. If OSM fails, import the timetable independently:

```powershell
py -3 .\scripts\prepare_city_data.py --skip-osm --download-ttc
# Or use a current manually downloaded official TTC GTFS archive:
py -3 .\scripts\prepare_city_data.py --skip-osm --gtfs-zip "$HOME\Downloads\completegtfs.zip"
```

Check schedule validity before demos. If a mounted timetable cannot be replaced while in use, stop transit, import and restart it. Recreate gasoline-analytics after a catalogue refresh. Attribute OpenStreetMap contributors (ODbL), [license](https://www.openstreetmap.org/copyright).

## Credentials and sources

Set credentials in the private root `.env` only; see `.env.example`. No key is necessary for Open-Meteo, imported TTC, or the regional public feeds. Never commit or paste credentials.

| Service | Real-data operation | Coverage / limitations |
|---|---|---|
| S1 | TomTom routing (`TOMTOM_API_KEY`) | Provider-estimated duration and delay; not direct GPS observation. |
| S2 | TomTom future route estimate (same key) | Provider forecast, distinct from the local unapproved historical model. See [S2](../services/traffic-predictor/README.md). |
| S3 | TomTom Traffic API; Toronto municipal restrictions; community reports | Provider incidents use a bounding rectangle. Sources remain separate. |
| S4 | TomTom Search API; imported OSM catalogue | Mapped parking locations, not global vacancy or price coverage. |
| S5 | Open-Meteo | Weather and air quality models; coverage settings and timestamp semantics apply. |
| S6 | Transitland (`TRANSITLAND_API_KEY`); imported TTC GTFS | Nearby stops and published departures, not live vehicle positions. Agency/stop time zone retained. |
| S7 | TomTom Search; OilAPI (`OIL_API_KEY`); imported catalogue and community reports | Worldwide station search and variable delayed price coverage; reports remain distinct. |

Worldwide searches accept arbitrary coordinates, with provider-dependent coverage. Page size is bounded to 50 where applicable. Provider failures must remain explicit rather than becoming empty results. Do not save external POI identifiers as local station IDs. General timestamps use UTC; route departures use the provider offset when available and custom departure input uses the browser's time zone.

## Regional observations

Strasbourg's municipal parking feed provides regional occupancy only; values older than 15 minutes, missing or inconsistent counts are unknown, and closed facilities are not available. The French Ministry of Economy fuel-price feed provides retailer reports in EUR/L; values older than 24 hours are labelled older. No conversion or invented price is applied. France's coordinate prefilter is coarse; actual results are distance-filtered. Unsupported locations return no data. These public feeds need no additional API key. TomTom restricted parking/fuel products are not used.

Sources: [Strasbourg parking](https://data.strasbourg.eu/explore/dataset/occupation-parkings-temps-reel/), [French fuel prices](https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2/).

## OilAPI quota and delayed prices

Set `OIL_API_KEY` and keep `OIL_API_DAILY_LIMIT=45` or lower. The local SQLite quota reservation caps usage at 45/day (UTC) and 8/minute, shared only by replicas on the same volume. Distributed instances need a shared counter. The provider's free-plan restrictions also apply; verify current account limits, disable paid upgrades and do not assume a guaranteed free allowance. The integration does not automatically retry or cache prices. Country-level prices are not station-level prices. Station coverage varies; never convert or label delayed prices as live. Local community report prices remain CAD/L and are tied to the imported catalogue.

## Start and verify

```powershell
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real config --quiet
docker compose @Real up -d --build
docker compose @Real ps
```

Sign in at http://localhost:3000 and test each operation with a location covered by its source. Check unavailable/error states and observation timestamps. Verify readiness independently; a healthy service does not guarantee provider availability. Do not run unnecessary provider calls during smoke testing.

To switch to labelled synthetic demo data, use only `docker-compose.yml` and `docker-compose.offline-demo.yml`. Do not combine the real and offline overlays. Separate gasoline and weather paths prevent demo observations from mixing with real data. Never use `docker compose down -v` for updates.

Provider references: [TomTom Routing](https://developer.tomtom.com/routing-api/documentation/routing/calculate-route), [TomTom Search](https://docs.tomtom.com/search-api/documentation/search-service/nearby-search), [TomTom incidents](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-incidents/incident-details), [Toronto municipal restrictions](https://gis.toronto.ca/arcgis/rest/services/cot_geospatial2/FeatureServer/5), [Open-Meteo](https://open-meteo.com/), [TTC GTFS](https://open.toronto.ca/dataset/merged-gtfs-ttc-routes-and-schedules/).

## Historical verification (initial real-data update)

The following figures describe the initial real-data update, not this revision. Existing backend suites: S1 57 passed; S2 138 passed; S3 114 passed, 21 skipped (PostGIS integration); S4 127 passed; S5 82 passed; S6 124 passed; S7 15 passed. New shared adapter tests: 8 passed. Frontend Node tests: 23 passed. TypeScript check passed. Total: 688 passing tests and 21 skipped across these runs. These are local regression tests, not proof of successful live API calls. Docker, cloud deployment, real provider credentials, real dataset import and browser behavior still require verification on the user's system. At that point, regional live parking occupancy and external fuel prices had not yet been added; later capabilities are described above. Public-source coverage is limited and may change. Real-data mode may omit services from discovery when readiness requirements are not met.
