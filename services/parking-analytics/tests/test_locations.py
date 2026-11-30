import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import HTTPException
import httpx
import pytest

from app.locations import LocationSearch

NOW = datetime(2026, 11, 25, 17, tzinfo=timezone.utc)


def features(*coordinates):
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {
        "type": "Point", "coordinates": [lon, lat]}, "properties": {"osm_id": index,
        "osm_type": "N", "name": "Example building", "housenumber": "100",
        "street": "King Street West", "city": city, "state": "Ontario", "country": "Canada"}}
        for index, (lat, lon, city) in enumerate(coordinates)]}


@pytest.fixture
def provider(client):
    state = SimpleNamespace(payload=features((43.6485, -79.3818, "Toronto")), status=200,
                            requests=0, now=0., error=None)
    def handler(request):
        state.requests += 1
        assert request.url.params["limit"] == "5"
        if state.error: raise state.error
        return httpx.Response(state.status, json=state.payload)
    search = client.app.state.locations
    asyncio.run(search.client.aclose())
    search.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    search.monotonic = lambda: state.now
    search.clock = lambda: NOW
    return state


def lookup(client, query="100 King Street W, Toronto, ON"):
    return client.get("/v1/parking/locations", params={"query": query})


def test_selected_coordinates_work_after_replica_cache_miss_without_provider_lookup(client, provider):
    match = lookup(client).json()["items"][0]
    original = client.get("/v1/parking/nearby", params={"location_id": match["location_id"]}).json()
    client.app.state.locations.locations.clear()
    provider.status = 503
    params = {name: match[name] for name in ("latitude", "longitude")}
    response = client.get("/v1/parking/nearby", params=params)
    assert response.status_code == 200, response.text
    assert response.json()["items"] == original["items"]
    centre = response.json()["location"]
    assert centre["source"] == "user_selected_coordinates"
    assert centre["resolved_at"] is None and centre["location_id"] is None
    assert provider.requests == 1
    assert client.get("/v1/parking/nearby", params={"location_id": match["location_id"]}).status_code == 404
    assert client.get("/v1/parking/nearby", params={"latitude": 0, "longitude": 0}).json()["items"] == []


@pytest.mark.parametrize("params", [
    {"latitude": 0}, {"longitude": 0}, {"latitude": 91, "longitude": 0},
    {"latitude": 0, "longitude": -181}, {"latitude": "nan", "longitude": 0},
    {"latitude": 0, "longitude": 0, "location_id": "loc_" + "a" * 24},
    {"latitude": 0, "longitude": 0, "resolved_at": "2026-11-25T17:00:00Z"},
])
def test_selected_coordinates_reject_invalid_partial_or_conflicting_inputs(client, params):
    assert client.get("/v1/parking/nearby", params=params).status_code == 422


def test_address_candidates_then_nearby_then_existing_details(client, provider):
    locations = lookup(client).json()
    assert locations["requires_selection"] and not locations["cached"]
    match = locations["items"][0]
    assert "Toronto" in match["label"] and match["match_type"] == "address"
    assert match["resolved_at"] == "2026-11-25T17:00:00Z"
    result = client.get("/v1/parking/nearby", params={"location_id": match["location_id"], "radius_m": 1000})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["location"] == match and "OpenStreetMap" in data["attribution"]
    assert [item["distance_m"] for item in data["items"]] == sorted(item["distance_m"] for item in data["items"])
    assert len(data["items"]) >= 2
    for item in data["items"]:
        assert item["distance_m"] <= 1000 and not item["occupancy"]["is_live"]
        detail = client.get("/v1/parking/facilities/" + item["facility_id"]).json()
        assert detail["facility"]["name"] == item["name"]
    assert provider.requests == 1


def test_ambiguity_is_returned_for_user_selection(client, provider):
    provider.payload = features((43.65, -79.38, "Toronto"), (42.99, -81.24, "London"))
    result = lookup(client, "King Street, Ontario").json()
    assert len(result["items"]) == 2 and result["requires_selection"]
    assert result["items"][0]["location_id"] != result["items"][1]["location_id"]


def test_radius_distances_filters_sorting_and_pagination(client, provider):
    from app.models import Facility
    provider.payload = features((0, 0, "Controlled equator point"))
    service = client.app.state.parking
    with service.lock:
        service.facilities = [Facility(facility_id=key, name=name, latitude=0, longitude=lon,
            capacity=10, facility_status=status) for key, name, lon, status in (
                ("near", "Zebra", .001, "open"), ("middle", "Alpha", .004, "closed"),
                ("outside", "Outside", .01, "open"))]
        service.snapshot = None
    selection = lookup(client).json()["items"][0]["location_id"]
    params = {"location_id": selection, "radius_m": 500}
    result = client.get("/v1/parking/nearby", params=params).json()
    assert [item["facility_id"] for item in result["items"]] == ["near", "middle"]
    assert result["items"][0]["distance_m"] == pytest.approx(111.195, abs=.01)
    page = client.get("/v1/parking/nearby", params={**params, "limit": 1, "offset": 1}).json()
    assert page["items"][0]["facility_id"] == "middle"
    assert page["pagination"]["total"] == 2 and not page["pagination"]["has_more"]
    named = client.get("/v1/parking/nearby", params={**params, "sort_by": "name"}).json()
    assert named["items"][0]["facility_id"] == "middle"
    opened = client.get("/v1/parking/nearby", params={**params, "facility_status": "open", "availability_status": "unknown"}).json()
    assert [item["facility_id"] for item in opened["items"]] == ["near"]
    assert provider.requests == 1


def test_unknown_locations_do_not_invent_coordinates_or_parking(client, provider):
    provider.payload = features()
    result = lookup(client).json()
    assert result["items"] == [] and not result["requires_selection"] and "No matching" in result["message"]
    assert lookup(client).json()["cached"] and provider.requests == 1


@pytest.mark.parametrize("query", ["", "ab", "123", "???", "a" * 201, "King\nToronto", "King\u200bToronto"])
def test_invalid_addresses_are_rejected_before_provider_request(client, provider, query):
    response = lookup(client, query)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_FAILED" and provider.requests == 0


def test_cache_survives_provider_outage_without_changing_resolution_time(client, provider):
    first = lookup(client).json()
    provider.status = 503
    provider.now += 2
    cached = lookup(client, "  100  King Street W, Toronto, ON ").json()
    assert cached["cached"] and cached["items"] == first["items"] and provider.requests == 1
    assert client.get("/v1/parking/nearby", params={"location_id": first["items"][0]["location_id"]}).status_code == 200
    assert lookup(client, "Other location Toronto").status_code == 503


@pytest.mark.parametrize("status,expected", [(429, 503), (503, 503), (500, 502), (302, 502)])
def test_provider_errors_are_meaningful_and_bounded(client, provider, status, expected):
    provider.status = status
    response = lookup(client)
    assert response.status_code == expected
    assert response.json()["error"]["retryable"]
    assert client.get("/health").status_code == 200


def test_timeout_and_malformed_provider_data(client, provider):
    provider.error = httpx.ReadTimeout("provider details should not leak")
    result = lookup(client)
    assert result.status_code == 504 and "provider details" not in result.text
    provider.error = None
    provider.payload = {"wrong": "schema"}
    provider.now += 2
    assert lookup(client).status_code == 502


def test_rate_limit_avoids_queueing_or_bursting_to_provider(client, provider):
    assert lookup(client).status_code == 200
    limited = lookup(client, "Another street Toronto")
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) >= 1
    assert provider.requests == 1


@pytest.mark.parametrize("feature", [None, {"properties": [], "geometry": {}},
    {"properties": {}, "geometry": None},
    {"properties": {}, "geometry": {"type": "Point", "coordinates": "12"}}])
def test_invalid_provider_features_return_upstream_error(client, provider, feature):
    provider.payload = {"type": "FeatureCollection", "features": [feature]}
    response = lookup(client)
    assert response.status_code == 502
    assert response.json()["error"]["retryable"]


@pytest.mark.parametrize("values", [{"radius_m": 0}, {"radius_m": 5001}, {"radius_m": "NaN"},
    {"limit": 101}, {"offset": -1}, {"sort_by": "bad"}, {"latitude": 12}])
def test_radius_search_validation(client, provider, values):
    location_id = lookup(client).json()["items"][0]["location_id"]
    response = client.get("/v1/parking/nearby", params={"location_id": location_id, **values})
    assert response.status_code == 422


def test_unknown_and_expired_location_selection(client, provider):
    match = lookup(client).json()["items"][0]["location_id"]
    provider.now = 3601
    result = client.get("/v1/parking/nearby", params={"location_id": match})
    assert result.status_code == 404 and "expired" in result.json()["error"]["message"]


def test_slow_catalog_search_does_not_block_health_or_location_cache(client, provider, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    selection = lookup(client).json()["items"][0]["location_id"]
    entered, release = Event(), Event()
    original_search = client.app.state.parking.search
    def slow_search(**kwargs):
        entered.set()
        assert release.wait(timeout=3)
        return original_search(**kwargs)
    monkeypatch.setattr(client.app.state.parking, "search", slow_search)
    with ThreadPoolExecutor(max_workers=2) as pool:
        nearby = pool.submit(client.get, "/v1/parking/nearby", params={"location_id": selection})
        try:
            assert entered.wait(timeout=1)
            health = pool.submit(client.get, "/health")
            assert health.result(timeout=1).status_code == 200
            cached = pool.submit(lookup, client)
            assert cached.result(timeout=1).json()["cached"]
        finally:
            release.set()
        assert nearby.result(timeout=2).status_code == 200


def test_geocoding_logs_do_not_expose_the_submitted_address(client, provider, caplog):
    import logging
    caplog.set_level(logging.INFO, logger="httpx")
    assert lookup(client).status_code == 200
    assert "King" not in caplog.text and "query-redacted" in caplog.text


def test_new_read_paths_retain_authentik_access_controls(identity):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as anonymous:
        assert anonymous.get("/v1/parking/locations", params={"query": "Toronto"}).status_code == 401
        assert anonymous.get("/v1/parking/nearby").status_code == 401
        assert anonymous.get("/v1/parking/locations", params={"query": "Toronto"},
            headers={"Authorization": "Bearer " + identity.token(roles=["service"], permissions=[])}).status_code == 403
