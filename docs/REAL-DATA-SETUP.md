# Smart City — real-data service update

This update adds an explicit real-data mode alongside the existing offline demonstration. Toronto is the initial supported city for municipal road restrictions and TTC schedules. Map catalogues can also cover London, Ontario. The application must not equate missing observations with zero congestion, free parking, a cheap fuel price, or a real-time arrival.

## Windows PowerShell setup

From the repository root, apply the patch ZIP using Expand-Archive -Force. Review git status before committing. Preserve your existing .env and database volumes.

```powershell
cd "$HOME\OneDrive\Desktop\CS4471\Smart-City-Microservices"
py -3 -m pip install tzdata
py -3 .\scripts\prepare_city_data.py --city toronto --download-ttc
```

The importer retrieves parking and fuel locations from OpenStreetMap via Overpass and the current official TTC static GTFS timetable. It saves only local files under ignored `data/city/`. The script validates timetable coverage and does not invent missing values. Check provider terms and attribution; OpenStreetMap contributors (ODbL), https://www.openstreetmap.org/copyright. Avoid repeatedly querying the public Overpass endpoint.

If the OSM download fails, TTC can be imported independently:

```powershell
py -3 .\scripts\prepare_city_data.py --skip-osm --download-ttc
```

If the TTC download URL changes, download the current ZIP from https://open.toronto.ca/dataset/merged-gtfs-ttc-routes-and-schedules/ and import it:

```powershell
py -3 .\scripts\prepare_city_data.py --skip-osm --gtfs-zip "$HOME\Downloads\completegtfs.zip"
```

To include London in the parking and gasoline catalogue, run `py -3 .\scripts\prepare_city_data.py --city toronto --city london`. This does not add London transit or municipal road restrictions. For an existing compatible Overpass JSON use `--osm-json PATH`.

## Traffic routing key

Obtain a TomTom developer API key at https://developer.tomtom.com/ and add `TOMTOM_API_KEY=<your key>` to the existing local `.env` file. Do not replace the file or commit the key. Check the account's quota and conditions. S1/S2 routing features require the key; missing credentials should be shown as unavailable rather than fake observations. The existing S2 local statistical model remains subject to its original training/approval requirements. See `services/traffic-predictor/S2_README.md`.

## Start and check

```powershell
$Real = @('-f','docker-compose.yml','-f','docker-compose.real-data.yml')
docker compose @Real config --quiet
docker compose @Real up -d --build
docker compose @Real ps
docker compose @Real logs --tail=60 live-traffic traffic-predictor construction-incidents parking-analytics weather-analytics transit-analytics gasoline-analytics frontend
```

Open http://localhost:3000, sign in and select a Toronto address. Test the following:

| Service | User action | Expected result when prerequisites are available |
|---|---|---|
| S1 Live Traffic | Choose destination and check route | Provider-estimated travel time and congestion; unavailable without provider credentials |
| S2 Traffic Predictor | Choose destination and future departure | Provider forecast, not a validated local model result |
| S3 Construction & Incidents | Search nearby official restrictions or community reports | Distinct sources, dates and meaningful empty state; submit community report separately |
| S4 Parking | Search near selected address | Mapped facilities; unknown occupancy and rates remain unknown |
| S5 Weather | Check conditions or next 24 hours | Open-Meteo values and forecast timestamps; errors remain visible |
| S6 Transit | Find a stop, select it and view departures | TTC published scheduled departures (not GPS or real-time arrival predictions) |
| S7 Gasoline | Find a station, compare or report observed prices | Mapped locations and reported prices, or explicitly unavailable prices |

If a real provider is temporarily unavailable, inspect the service logs rather than falling back to invented data. After refreshing a map catalogue, recreate the gasoline container to import it (`docker compose @Real up -d --force-recreate gasoline-analytics`). If an imported timetable cannot be replaced while the container is reading it, stop transit temporarily and restart after importing. Review the timetable validity date and re-import when needed.

The frontend and backend require rebuilds. Authentik and the registry configuration do not need manual edits for this patch. Never run `docker compose down -v` to apply the update. To switch back to the existing offline demonstration, use only the base and offline overlay:

```powershell
$Demo = @('-f','docker-compose.yml','-f','docker-compose.offline-demo.yml')
docker compose @Demo up -d --build
```

Do not combine the real-data and offline-demo overlays. Separate weather and gasoline SQLite paths prevent reuse of synthetic demo records in real mode.

## Verification and limitations

Existing backend suites: S1 57 passed; S2 138 passed; S3 114 passed, 21 skipped (PostGIS integration); S4 127 passed; S5 82 passed; S6 124 passed; S7 15 passed. New shared adapter tests: 8 passed. Frontend Node tests: 23 passed. TypeScript check passed. Total: 688 passing tests and 21 skipped across these runs. These are local regression tests, not proof of successful live API calls. Docker, cloud deployment, real provider credentials, real dataset import and browser behavior still require verification on the user's system. No live parking occupancy, commercial fuel-price feed, live transit vehicle feed or GPS traffic ingestion has been added. Public-source coverage is limited and may change. Real-data mode may omit services from discovery when readiness requirements are not met.

Sources: https://developer.tomtom.com/routing-api/documentation/routing/calculate-route ; https://gis.toronto.ca/arcgis/rest/services/cot_geospatial2/FeatureServer/5 ; https://open-meteo.com/ ; https://open.toronto.ca/dataset/merged-gtfs-ttc-routes-and-schedules/ ; https://www.openstreetmap.org/copyright .
