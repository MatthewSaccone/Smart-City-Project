from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import sqlite3
from threading import Event
from types import SimpleNamespace

import pytest

from app.datasets import StoredFeed
from app.errors import RedactLocationQueries
from app.ingestion import ParkingIngestion
from app.models import Facility, ParkingFee, ParkingRate
from app.service import ParkingService
from test_fallback import live_service
from test_ingestion import publisher
from test_parking import BOUNDS

NOW = datetime(2026, 11, 25, 17, tzinfo=timezone.utc)


def test_optional_cache_recovers_after_initial_connection_failure(tmp_path, monkeypatch):
    import app.cache as cache_module
    connect = cache_module.sqlite3.connect
    state = SimpleNamespace(available=False, now=NOW)
    def connection(*args, **kwargs):
        if not state.available:
            raise sqlite3.OperationalError("temporary cache outage")
        return connect(*args, **kwargs)
    monkeypatch.setattr(cache_module.sqlite3, "connect", connection)
    path = str(tmp_path / "recoverable.sqlite")
    service = ParkingService(cache_path=path, clock=lambda: state.now)
    manager = ParkingIngestion(service)
    manager.refresh_once()
    original_receipt = service.snapshot.service_updated_at
    assert service.catalog_available and service.prices and service.snapshot
    state.available = True
    state.now += timedelta(seconds=30)
    manager.refresh_once()
    assert service.cache.path == path
    retained = service.cache.read_streams(manager.namespace)
    assert set(retained) == {"catalog", "pricing", "occupancy"}
    assert retained["occupancy"].received_at == original_receipt


def test_unchanged_aggregate_retries_failed_persistence_with_original_receipt(tmp_path, monkeypatch):
    state = SimpleNamespace(now=NOW)
    service = ParkingService(cache_path=str(tmp_path / "aggregate.sqlite"), clock=lambda: state.now)
    write = service.cache.write
    calls = []
    def flaky(snapshot):
        calls.append(snapshot.service_updated_at)
        if len(calls) == 1:
            raise sqlite3.OperationalError("temporary write outage")
        write(snapshot)
    monkeypatch.setattr(service.cache, "write", flaky)
    service.refresh()
    assert service.feed_available and service.snapshot.service_updated_at == NOW
    state.now += timedelta(seconds=30)
    service.refresh()
    assert calls == [NOW, NOW]
    assert service.cache.read().service_updated_at == NOW


@pytest.mark.parametrize("stream", ["catalog", "pricing", "occupancy"])
def test_unchanged_stream_retries_failed_persistence_with_original_receipt(stream, tmp_path, monkeypatch):
    service = ParkingService(cache_path=str(tmp_path / "streams.sqlite"), clock=lambda: NOW + timedelta(seconds=30))
    manager = ParkingIngestion(service)
    write = service.cache.write_stream
    failed = []
    def flaky(namespace, name, payload, received_at):
        if name == stream and not failed:
            failed.append(name)
            raise sqlite3.OperationalError("temporary write outage")
        write(namespace, name, payload, received_at)
    monkeypatch.setattr(service.cache, "write_stream", flaky)
    feeds = publisher.demo_feeds()
    for name in ("catalog", "pricing", "occupancy"):
        manager.install(name, StoredFeed(payload=feeds[name].model_dump(mode="json"), received_at=NOW))
    assert stream not in service.cache.read_streams(manager.namespace)
    manager.install(stream, StoredFeed(payload=feeds[stream].model_dump(mode="json"), received_at=NOW + timedelta(seconds=30)))
    assert service.cache.read_streams(manager.namespace)[stream].received_at == NOW


def test_inconsistent_provider_congestion_is_rejected_without_overwriting_known_data():
    service, source = live_service()
    before = service.snapshot
    first = source.feed.items[0].model_copy(update={"congestion": "full"})
    source.feed = source.feed.model_copy(update={"items": [first, *source.feed.items[1:]]})
    service.refresh()
    assert service.snapshot == before and not service.feed_available


def test_catalog_change_revalidates_unchanged_occupancy_and_restores_it_after_rollback():
    service = ParkingService(clock=lambda: NOW)
    manager = ParkingIngestion(service)
    feeds = publisher.demo_feeds()
    records = {name: StoredFeed(payload=feed.model_dump(mode="json"), received_at=NOW) for name, feed in feeds.items()}
    for name in ("catalog", "pricing", "occupancy"):
        manager.install(name, records[name])
    original_receipt = service.snapshot.service_updated_at
    catalog = feeds["catalog"].model_dump(mode="json")
    catalog["facilities"][0]["capacity"] = 1
    manager.install("catalog", StoredFeed(payload=catalog, received_at=NOW))
    assert service.snapshot is None
    with pytest.raises(ValueError):
        manager.install("occupancy", records["occupancy"])
    manager.install("catalog", records["catalog"])
    manager.install("occupancy", records["occupancy"])
    assert service.snapshot is not None and service.snapshot.service_updated_at == original_receipt


def test_empty_tariff_is_unavailable_not_a_live_free_price():
    service = ParkingService(clock=lambda: NOW)
    manager = ParkingIngestion(service)
    manager.refresh_once()
    pricing = publisher.demo_feeds()["pricing"].model_dump(mode="json")
    pricing["simulated"] = False
    pricing["facilities"]["demo-central"].update(rates=[], additional_fees=[])
    manager.install("pricing", StoredFeed(payload=pricing, received_at=NOW))
    detail = service.detail(service.facilities[0], NOW)
    assert detail.pricing.rates == [] and detail.pricing.currency is None
    assert detail.pricing.data_status == "unavailable" and not detail.pricing.is_live
    assert detail.pricing.source_updated_at is None and detail.pricing.service_updated_at is None


def test_unknown_occupancy_retains_actual_receipt_and_source_without_inventing_counts():
    service = ParkingService(clock=lambda: NOW)
    service.refresh()
    unknown = next(item for item in service.facilities if item.facility_id == "demo-north")
    detail = service.detail(unknown, NOW)
    assert detail.occupancy.estimated_occupied_spaces is None
    assert detail.occupancy.data_status == "unavailable" and not detail.occupancy.is_live
    assert detail.occupancy.source == "simulated_fixture"
    assert detail.occupancy.service_updated_at == service.snapshot.service_updated_at


@pytest.mark.parametrize("kind", ["aggregate", "stream"])
def test_slow_optional_disk_persistence_does_not_block_parking_reads(kind, monkeypatch):
    service = ParkingService(clock=lambda: NOW)
    manager = ParkingIngestion(service)
    manager.refresh_once()
    entered, release = Event(), Event()
    def slow_write(*args):
        entered.set()
        assert release.wait(timeout=3)
    if kind == "aggregate":
        service.snapshot = None
        monkeypatch.setattr(service.cache, "write", slow_write)
        writer = service.refresh
    else:
        pricing = publisher.demo_feeds()["pricing"].model_dump(mode="json")
        pricing["facilities"]["demo-central"]["rates"][0]["amount"] = 4
        monkeypatch.setattr(service.cache, "write_stream", slow_write)
        writer = lambda: manager.install("pricing", StoredFeed(payload=pricing, received_at=NOW))
    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(writer)
        try:
            assert entered.wait(timeout=1)
            reading = pool.submit(service.detail, service.facilities[0], NOW)
            assert reading.result(timeout=.5).facility.facility_id == "demo-central"
        finally:
            release.set()
        writing.result(timeout=2)


def test_descending_name_order_keeps_deterministic_ascending_id_ties(client):
    service = client.app.state.parking
    with service.lock:
        service.facilities = [item.model_copy(update={"name": "Same name"}) for item in service.facilities]
    response = client.get("/v1/parking/facilities", params={**BOUNDS, "sort_order": "desc"})
    assert response.status_code == 200
    ids = [item["facility_id"] for item in response.json()["items"]]
    assert ids == sorted(ids)


@pytest.mark.parametrize("model,values", [(Facility, {"facility_id": "test", "name": " ", "latitude": 0, "longitude": 0, "capacity": 1}),
    (ParkingFee, {"fee_id": "test", "label": " ", "amount": 1}),
    (ParkingRate, {"rate_id": "test", "label": " ", "amount": 1, "unit": "hour"})])
def test_blank_display_labels_are_rejected(model, values):
    with pytest.raises(ValueError): model.model_validate(values)


def test_access_log_filter_redacts_location_but_keeps_request_metadata():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s - %s %s %s %s",
        ("127.0.0.1", "GET", "/v1/parking/locations?query=private+address", "HTTP/1.1", 200), None)
    assert RedactLocationQueries().filter(record)
    assert "private" not in record.getMessage() and "200" in record.getMessage()


def test_unsupported_method_has_consistent_error_code_and_request_id(client):
    response = client.patch("/v1/parking/facilities/demo-central")
    assert response.status_code == 405
    error = response.json()["error"]
    assert error["code"] == "METHOD_NOT_ALLOWED"
    assert error["request_id"] == response.headers["X-Request-ID"]
