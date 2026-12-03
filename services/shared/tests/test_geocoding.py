"""Offline regression checks for the shared lookup engine and adapter boundary."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from shared.geocoding import PhotonLocationSearch, normalized_query


class TestAdapter(PhotonLocationSearch):
    __test__ = False
    env_prefix = "TEST_PHOTON"
    service_name = "Test"
    user_agent = "SCMS-Test/1.0"
    selection_message = "Choose a test location."
    location_model = SimpleNamespace
    response_model = SimpleNamespace


@pytest.mark.parametrize("query", ["ab", "12345", "a\x00bc"])
def test_reject_invalid_queries(query):
    with pytest.raises(HTTPException) as error:
        normalized_query(query)
    assert error.value.status_code == 422


def test_service_configuration_preserves_https_guard(monkeypatch):
    monkeypatch.setenv("TEST_PHOTON_GEOCODE_URL", "http://untrusted.example/api/")
    with pytest.raises(ValueError, match="TEST_PHOTON_GEOCODE_URL"):
        TestAdapter(clock=lambda: None)


def test_cache_rate_limit_and_selection_are_shared_without_real_requests():
    calls = []
    now = [0.0]
    instant = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def handler(request):
        calls.append(request.url)
        return httpx.Response(200, json={"type": "FeatureCollection", "features": [{
            "geometry": {"type": "Point", "coordinates": [-81.24, 42.99]},
            "properties": {"osm_id": 1, "osm_type": "N", "name": "Library", "city": "London"},
        }]})

    async def run():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        search = TestAdapter(client=client, clock=lambda: instant, monotonic=lambda: now[0])
        try:
            first = await search.search("Library London")
            second = await search.search("  library   london ")
            assert first.message == search.selection_message
            assert not first.cached and second.cached
            assert first.items[0].resolved_at == instant
            assert search.selected(first.items[0].location_id) is first.items[0]
            assert len(calls) == 1
            with pytest.raises(HTTPException) as error:
                await search.search("Another address")
            assert error.value.status_code == 429
            now[0] = search.ttl + 1
            with pytest.raises(HTTPException) as error:
                search.selected(first.items[0].location_id)
            assert error.value.status_code == 404
            assert not (await search.search("Library London")).cached
            assert len(calls) == 2
        finally:
            await search.close()

    asyncio.run(run())
