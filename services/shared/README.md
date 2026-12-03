# Shared Python runtime

Imported as `shared` by the domain services. Each service Dockerfile copies this directory into its own image; it is not a separate network service. Keep service-local models and persistence in the owning service.

| Module | Responsibility |
|---|---|
| `auth.py`, `service_tokens.py` | Access-token validation and machine token acquisition |
| `registry_client.py` | Registration, lease heartbeat and deregistration |
| `geocoding.py`, `http_errors.py` | Reusable S4/S6 Photon lookups, request IDs, error envelopes and log redaction |
| `city_data.py`, `published_transit.py` | Imported data and timetable handling |
| `global_city_provider.py`, `regional_observations.py`, `transitland_provider.py`, `oilapi_provider.py` | External provider normalization and limits |
| `testing_identity.py`, `tests/` | Offline test identity and regression tests |

Run `python -m pytest -q -ra tests` from this directory with `PYTHONPATH` including `services/`. See the CI workflow for dependencies. Never issue real provider requests or use production credentials in unit tests.
