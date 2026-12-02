"""Regressions for observed S6 cache, routing, calendar and concurrency defects."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from threading import Event

from fastapi.testclient import TestClient
import pytest

import app.main as main
from app.models import Calendar, Occupancy, ScheduleDataset
from app.repository import Repository
from conftest import AREA, NOW

ARRIVALS = "/v1/transit/stops/stop-102/arrivals"


def test_valid_updates_survive_cache_write_failure_and_retry_original_receipt(client, configuration, monkeypatch):
    repo = client.app.state.repository
    save = repo.database.save
    def fail(*args):
        raise OSError("private filesystem information")
    monkeypatch.setattr(repo.database, "save", fail)
    payload = json.loads(repo.schedule_path.read_text())
    payload["stops"][0]["name"] = "New published station name"
    repo.schedule_path.write_text(json.dumps(payload))
    repo.refresh()
    assert repo.schedule_available and repo.schedule.data.stops[0].name == "New published station name"
    assert client.get("/v1/transit/stops", params=AREA).status_code == 200
    assert "schedule" in repo.pending
    received = repo.schedule.received_at
    configuration.now += timedelta(seconds=5)
    monkeypatch.setattr(repo.database, "save", save)
    repo.refresh()
    assert repo.pending == {} and repo.schedule.received_at == received
    assert Repository().schedule.received_at == received
    assert Repository().schedule.data.stops[0].name == "New published station name"


def test_corrupt_optional_cache_does_not_prevent_valid_file_startup_and_can_recover(configuration, monkeypatch, identity):
    import os
    from pathlib import Path
    path = Path(os.environ["TRANSIT_DATABASE_PATH"])
    path.write_bytes(b"not a SQLite database" * 20)
    with TestClient(main.app, headers={"Authorization": "Bearer " + identity.token()}) as api:
        repo = api.app.state.repository
        assert api.get("/health").status_code == api.get("/ready").status_code == 200
        assert api.get(ARRIVALS).json()["items"]
        assert set(repo.pending) == {"schedule", "live"}
        # Only this test's corrupt, disposable cache is removed.
        path.unlink()
        repo.refresh()
        assert repo.pending == {} and Repository().schedule is not None


def test_slow_cache_write_does_not_hold_the_snapshot_read_lock(client, monkeypatch):
    repo = client.app.state.repository
    entered, release = Event(), Event()
    def blocked(*args):
        entered.set()
        assert release.wait(timeout=3)
    monkeypatch.setattr(repo.database, "save", blocked)
    payload = repo.schedule.data.model_dump(mode="json")
    payload["stops"][0]["name"] = "Published before persistence"
    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(repo.install, "schedule", payload, repo.clock())
        try:
            assert entered.wait(timeout=1)
            reader = pool.submit(client.get, "/v1/transit/stops", params=AREA)
            response = reader.result(timeout=1)
            assert response.status_code == 200
            assert any(item["name"] == "Published before persistence" for item in response.json()["items"])
        finally:
            release.set()
        writer.result(timeout=2)


def test_loop_trip_does_not_apply_one_live_estimate_to_two_visits(client, fresh):
    repo = client.app.state.repository
    payload = repo.schedule.data.model_dump(mode="json")
    trip = next(item for item in payload["trips"] if item["trip_id"] == "trip-5-1200")
    trip["stop_times"].append({"stop_id": "stop-102", "arrival_seconds": 12*3600+1200, "departure_seconds": 12*3600+1260})
    repo.schedule_path.write_text(json.dumps(payload))
    repo.refresh()
    assert not repo.live_available
    result = client.get(ARRIVALS).json()
    visits = [item for item in result["items"] if item["trip_id"] == "trip-5-1200"]
    assert len(visits) == 2
    assert {item["arrival"]["display_at"] for item in visits} == {"2026-11-22T12:00:00Z", "2026-11-22T12:20:00Z"}
    assert all(item["arrival"]["estimated_at"] is None for item in visits)
    delays = client.get("/v1/transit/delays", params={"route_id": "route-5"}).json()
    assert delays["coverage_status"] == "unavailable" and delays["items"] == []


def test_exception_only_calendar_uses_explicit_operating_dates():
    calendar = Calendar(service_id="special", start_date=NOW.date(), end_date=NOW.date(),
        weekdays=[], added_dates=[NOW.date()])
    assert calendar.operates(NOW.date()) and not calendar.operates((NOW + timedelta(days=1)).date())
    with pytest.raises(ValueError):
        Calendar(service_id="never", start_date=NOW.date(), end_date=NOW.date(), weekdays=[])


@pytest.mark.parametrize("category,field", [("stops", "name"), ("routes", "short_name"), ("agencies", "name")])
def test_blank_display_labels_are_rejected(client, category, field):
    payload = client.app.state.repository.schedule.data.model_dump(mode="json")
    payload[category][0][field] = "  "
    with pytest.raises(ValueError):
        ScheduleDataset.model_validate(payload)


def test_opaque_stop_ids_with_slashes_can_be_selected(client):
    repo = client.app.state.repository
    payload = repo.schedule.data.model_dump(mode="json")
    payload["stops"][0]["stop_id"] = "agency:stop/102"
    for trip in payload["trips"]:
        for stop_time in trip["stop_times"]:
            if stop_time["stop_id"] == "stop-102": stop_time["stop_id"] = "agency:stop/102"
    repo.install("schedule", payload, repo.clock())
    response = client.get("/v1/transit/stops/agency%3Astop%2F102/arrivals")
    assert response.status_code == 200 and response.json()["stop_id"] == "agency:stop/102"


def test_slow_synchronous_arrivals_do_not_block_liveness(client, monkeypatch):
    entered, release = Event(), Event()
    original = client.app.state.transit.arrivals
    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=3)
        return original(*args, **kwargs)
    monkeypatch.setattr(client.app.state.transit, "arrivals", blocked)
    with ThreadPoolExecutor(max_workers=2) as pool:
        arrival = pool.submit(client.get, ARRIVALS)
        try:
            assert entered.wait(timeout=1)
            assert pool.submit(client.get, "/health").result(timeout=1).status_code == 200
        finally:
            release.set()
        assert arrival.result(timeout=2).status_code == 200


def test_partial_startup_failure_closes_existing_resources(monkeypatch):
    calls = []
    class Geocoder:
        async def close(self): calls.append("geocoder-closed")
    class FakeRepository:
        database = object()
        def refresh(self): calls.append("refreshed")
        def start(self): raise RuntimeError("controlled worker failure")
        def close(self): calls.append("repository-closed")
    monkeypatch.setattr(main, "LocationSearch", Geocoder)
    monkeypatch.setattr(main, "Repository", FakeRepository)
    with pytest.raises(RuntimeError, match="controlled worker failure"):
        with TestClient(main.app): pass
    assert calls == ["refreshed", "geocoder-closed", "repository-closed"]


def test_geographic_and_name_search_keep_stops_without_advertised_routes(client):
    repo = client.app.state.repository
    payload = repo.schedule.data.model_dump(mode="json")
    payload["stops"].append({"stop_id": "unserved", "name": "Unserved published stop",
        "latitude": AREA["latitude"], "longitude": AREA["longitude"]})
    repo.install("schedule", payload, repo.clock())
    geographic = client.get("/v1/transit/stops", params=AREA).json()
    assert any(item["stop_id"] == "unserved" and not item["route_ids"] for item in geographic["items"])
    named = client.get("/v1/transit/stops/search", params={"query": "Unserved"}).json()["items"]
    assert len(named) == 1 and named[0]["serving_routes"] == []
    assert client.get("/v1/transit/stops/search", params={"query": "Unserved", "mode": "bus"}).json()["items"] == []
    assert client.get("/v1/transit/stops/unserved/arrivals").json()["items"] == []


@pytest.mark.parametrize("field", ["passenger_count", "capacity", "occupancy_percent"])
@pytest.mark.parametrize("value", [False, True])
def test_boolean_measurements_cannot_become_zero_or_one_passengers(field, value):
    data = {"route_id": "route-5", "vehicle_id": None, "occupancy_level": "unknown",
        "passenger_count": None, "capacity": None, "occupancy_percent": None, "observed_at": NOW,
        field: value}
    with pytest.raises(ValueError): Occupancy.model_validate(data)


def test_past_window_boundary_uses_receipt_not_later_evaluation(client, monkeypatch):
    repo = client.app.state.repository
    monkeypatch.setattr(repo, "clock", lambda: NOW + timedelta(seconds=10))
    accepted = client.get(ARRIVALS, params={"start_at": (NOW-timedelta(minutes=5)).isoformat()})
    assert accepted.status_code == 200
    rejected = client.get(ARRIVALS, params={"start_at": (NOW-timedelta(minutes=5, microseconds=1)).isoformat()})
    assert rejected.status_code == 422


def test_clock_rollback_cannot_make_future_cached_updates_fresh(client, fresh, configuration):
    configuration.now = NOW - timedelta(seconds=30)
    result = client.get(ARRIVALS).json()
    assert result["provenance"]["live_update_status"] == "unavailable"
    assert result["provenance"]["is_live"] is False
    assert all(event["estimated_at"] is None and event["basis"] == "schedule"
        for row in result["items"] for event in (row["arrival"], row["departure"]) if event)
