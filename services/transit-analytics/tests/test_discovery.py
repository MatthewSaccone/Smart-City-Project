import asyncio
import logging
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest

import app.main as main
from conftest import NOW


def points(*coordinates):
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {
        "type": "Point", "coordinates": [lon, lat]}, "properties": {"osm_id": index,
        "osm_type": "N", "name": "Controlled destination", "street": "King Street",
        "city": city, "country": "Canada"}} for index, (lat, lon, city) in enumerate(coordinates)]}


@pytest.fixture
def provider(client):
    state = SimpleNamespace(payload=points((43.0096, -81.2737, "London")), status=200, requests=0, now=0., error=None)
    def handle(request):
        state.requests += 1
        if state.error: raise state.error
        return httpx.Response(state.status, json=state.payload)
    search = client.app.state.locations
    asyncio.run(search.client.aclose())
    search.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    search.monotonic, search.clock = lambda: state.now, lambda: NOW
    return state


def lookup(client, query="King Street, London, Ontario"):
    return client.get("/v1/transit/locations", params={"query": query})


def test_selected_coordinates_work_after_replica_cache_miss_without_provider_lookup(client, provider):
    match = lookup(client).json()["items"][0]
    original = client.get("/v1/transit/nearby", params={"location_id": match["location_id"]}).json()
    client.app.state.locations.locations.clear()
    provider.status = 503
    response = client.get("/v1/transit/nearby", params={name: match[name] for name in ("latitude", "longitude")})
    assert response.status_code == 200, response.text
    assert response.json()["items"] == original["items"]
    centre = response.json()["location"]
    assert centre["source"] == "user_selected_coordinates"
    assert centre["resolved_at"] is None and centre["location_id"] is None
    assert provider.requests == 1
    assert client.get("/v1/transit/nearby", params={"location_id": match["location_id"]}).status_code == 404
    assert client.get("/v1/transit/nearby", params={"latitude": 0, "longitude": 0}).json()["items"] == []


@pytest.mark.parametrize("params", [
    {"latitude": 0}, {"longitude": 0}, {"latitude": -91, "longitude": 0},
    {"latitude": 0, "longitude": 181}, {"latitude": "nan", "longitude": 0},
    {"latitude": 0, "longitude": 0, "location_id": "loc_" + "a" * 24},
    {"latitude": 0, "longitude": 0, "resolved_at": "2026-11-25T17:00:00Z"},
])
def test_selected_coordinates_reject_invalid_partial_or_conflicting_inputs(client, params):
    assert client.get("/v1/transit/nearby", params=params).status_code == 422


def test_stop_and_route_names_work_without_external_geocoding(client, provider):
    result = client.get("/v1/transit/stops/search", params={"query": "  CENTRAL  "}).json()
    assert result["items"][0]["name"] == "Central Station"
    assert result["items"][0]["distance_m"] is None
    assert {route["short_name"] for route in result["items"][0]["serving_routes"]} == {"5", "12"}
    routes = client.get("/v1/transit/routes/search", params={"query": "５"}).json()
    assert [route["route_id"] for route in routes["items"]] == ["route-5"]
    stops = client.get("/v1/transit/routes/route-5/stops").json()
    assert {stop["stop_id"] for stop in stops["items"]} == {"stop-102", "stop-103"}
    assert client.get("/v1/transit/stops/stop-102/arrivals").status_code == 200
    assert provider.requests == 0


def test_name_ambiguity_mode_filters_sorting_and_pagination(client):
    response = client.get("/v1/transit/stops/search", params={"query": "Station"}).json()
    assert response["pagination"]["total"] == 2
    assert {item["stop_id"] for item in response["items"]} == {"stop-102", "stop-999"}
    page = client.get("/v1/transit/stops/search", params={"query": "Station", "limit": 1, "offset": 1}).json()
    assert len(page["items"]) == 1 and page["pagination"]["total"] == 2
    assert not page["pagination"]["has_more"]
    buses = client.get("/v1/transit/stops/search", params={"query": "Station", "mode": "bus"}).json()
    assert [item["stop_id"] for item in buses["items"]] == ["stop-102"]
    assert client.get("/v1/transit/stops/search", params={"query": "Nothing found"}).json()["items"] == []
    assert client.get("/v1/transit/routes/unknown/stops").status_code == 404


@pytest.mark.parametrize("query", ["", " ", "???", "a"*201, "Central\nStation"])
def test_invalid_name_queries_are_rejected(client, query):
    assert client.get("/v1/transit/stops/search", params={"query": query}).status_code == 422


def test_address_selection_nearby_then_original_arrivals(client, provider):
    provider.payload = points((43.0096, -81.2737, "London"), (43.65, -79.38, "Toronto"))
    result = lookup(client).json()
    assert "transit stops" in result["message"] and "parking" not in result["message"]
    assert result["requires_selection"] and len(result["items"]) == 2
    selected = result["items"][0]
    nearby = client.get("/v1/transit/nearby", params={"location_id": selected["location_id"], "radius_m": 1500, "mode": "bus"}).json()
    assert {item["stop_id"] for item in nearby["items"]} == {"stop-102", "stop-103"}
    assert nearby["items"][0]["distance_m"] == pytest.approx(53.599, abs=.1)
    assert nearby["items"][0]["serving_routes"] and nearby["location"] == selected
    assert "OpenStreetMap" in nearby["attribution"]
    assert client.get("/v1/transit/stops/" + nearby["items"][0]["stop_id"] + "/arrivals").status_code == 200


def test_lookup_cache_retains_original_time_and_works_during_outage(client, provider):
    original = lookup(client).json()
    provider.status, provider.now = 503, 2
    cached = lookup(client).json()
    assert cached["cached"] and cached["items"] == original["items"] and provider.requests == 1
    assert lookup(client, "Different location, London").status_code == 503
    assert client.get("/v1/transit/nearby", params={"location_id": original["items"][0]["location_id"]}).status_code == 200
    assert client.get("/v1/transit/stops/search", params={"query": "Central"}).status_code == 200
    provider.now = 3601
    assert client.get("/v1/transit/nearby", params={"location_id": original["items"][0]["location_id"]}).status_code == 404


def test_provider_no_match_and_local_throttle_are_explicit(client, provider):
    provider.payload = points()
    empty = lookup(client).json()
    assert empty["items"] == [] and not empty["requires_selection"]
    limited = lookup(client, "Other street, London")
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) >= 1
    assert provider.requests == 1


@pytest.mark.parametrize("status,expected", [(429, 503), (503, 503), (500, 502), (302, 502)])
def test_upstream_failures_do_not_stop_transit(client, provider, status, expected):
    provider.status = status
    response = lookup(client)
    assert response.status_code == expected and response.json()["error"]["retryable"]
    assert client.get("/health").status_code == client.get("/v1/transit/stops/stop-102/arrivals").status_code == 200


@pytest.mark.parametrize("feature", [None, {"properties": [], "geometry": {}},
    {"properties": {}, "geometry": {"type": "LineString", "coordinates": []}}])
def test_malformed_provider_data_is_an_upstream_error(client, provider, feature):
    provider.payload = {"type": "FeatureCollection", "features": [feature]}
    assert lookup(client).status_code == 502


def test_provider_timeout_is_sanitized_and_query_is_not_logged(client, provider, caplog):
    provider.error = httpx.ReadTimeout("private provider details")
    caplog.set_level(logging.INFO, logger="httpx")
    response = lookup(client, "Private destination, London")
    assert response.status_code == 504 and "private provider details" not in response.text
    assert "Private destination" not in caplog.text and "query-redacted" in caplog.text


@pytest.mark.parametrize("changes", [{"radius_m": 0}, {"radius_m": 20001}, {"radius_m": "NaN"},
    {"limit": 101}, {"offset": -1}, {"sort_by": "bad"}, {"unexpected": "bad"}])
def test_nearby_query_validation(client, provider, changes):
    selection = lookup(client).json()["items"][0]["location_id"]
    assert client.get("/v1/transit/nearby", params={"location_id": selection, **changes}).status_code == 422


def test_discovery_keeps_latest_authentik_policy(identity):
    with TestClient(main.app) as api:
        for path in ("/v1/transit/stops/search?query=Central", "/v1/transit/routes/search?query=5",
            "/v1/transit/routes/route-5/stops", "/v1/transit/locations?query=London", "/v1/transit/nearby"):
            assert api.get(path).status_code == 401
        denied = identity.token(roles=["service"], permissions=[])
        rejected = api.get("/v1/transit/stops/search", params={"query": "Central"}, headers={"Authorization": "Bearer " + denied})
        assert rejected.status_code == 403 and rejected.json()["error"]["code"] == "FORBIDDEN"


def test_filtered_discovery_retains_names_for_all_serving_routes(client):
    match = client.get("/v1/transit/stops/search", params={"query": "Central", "mode": "bus"}).json()["items"][0]
    assert match["route_ids"] == ["route-5"] and match["modes"] == ["bus"]
    assert {route["route_id"] for route in match["serving_routes"]} == {"route-5", "route-12"}
