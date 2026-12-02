# Worldwide location search

Run with docker-compose.yml and docker-compose.real-data.yml (not offline-demo). Configure TOMTOM_API_KEY with Traffic API, Search API and Routing API; configure TRANSITLAND_API_KEY for transit. Existing .env, databases and dataset mounts stay untouched.

S3 defaults to current provider incidents (bounding rectangle, not exact circle). Toronto municipal restrictions and community reports remain separate. S4 defaults to nearby provider parking and retains an explicit imported catalogue option. S7 defaults to worldwide nearby fuel stations. Existing CAD price reports and comparisons are restricted to the imported station catalogue; no international price reporting, live prices, rates or live parking occupancy are implied. Do not persist external POI identifiers as local station IDs. Provider data is obtained on request, not synthesized. Provider failure is an error, not an empty search result. Maximum returned page is 50, with an indicator of additional results when known.

Search uses arbitrary coordinates; provider coverage varies by country. No city whitelist. General timestamps use UTC; route departure displays provider local offset if available. Transitland arrival times retain the agency/stop time zone. Custom departure input is in the user's device time zone. Offline functionality remains available with the original configuration. Existing local reporting prices stay CAD/L.

Documentation: https://docs.tomtom.com/search-api/documentation/search-service/nearby-search ; https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-incidents/incident-details .
