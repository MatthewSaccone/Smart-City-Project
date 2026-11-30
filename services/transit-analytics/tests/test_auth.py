"""S6 resource-server regression coverage for the team's Authentik migration."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

import app.main as main
from conftest import AREA


@pytest.mark.parametrize("path,params", [
    ("/v1/transit/stops", AREA), ("/v1/transit/routes", AREA),
    ("/v1/transit/stops/stop-102/arrivals", {}),
    ("/v1/transit/delays", {"route_id": "route-5"}),
    ("/v1/transit/disruptions", {"route_id": "route-5"}),
    ("/v1/transit/occupancy", {"route_id": "route-5"}),
    ("/v1/transit/stops/search", {"query": "Central"}),
    ("/v1/transit/routes/search", {"query": "5"}),
    ("/v1/transit/routes/route-5/stops", {}),
    ("/v1/transit/locations", {"query": "London"}), ("/v1/transit/nearby", {}),
])
def test_all_business_reads_require_identity(path, params):
    with TestClient(main.app) as api:
        for headers in ({}, {"Authorization": "Bearer not-a-token"}):
            response = api.get(path, params=params, headers=headers)
            assert response.status_code == 401
            error = response.json()["error"]
            assert error["code"] == "AUTHENTICATION_REQUIRED"
            assert error["request_id"] == response.headers["X-Request-ID"]
        assert api.get("/").status_code == api.get("/health").status_code == api.get("/ready").status_code == 200


@pytest.mark.parametrize("overrides", [
    {"scope": "different"}, {"aud": "other-api"}, {"iss": "https://untrusted.example"},
    {"exp": int((datetime.now(timezone.utc)-timedelta(minutes=1)).timestamp())},
])
def test_invalid_verified_claims_fail_closed(client, identity, overrides):
    response = client.get("/v1/transit/stops/search", params={"query": "Central"},
        headers={"Authorization": "Bearer " + identity.token(**overrides)})
    assert response.status_code == 401 and response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


@pytest.mark.parametrize("roles,permissions,status", [
    (["service"], ["s6:read"], 200), (["service"], ["s4:read"], 403),
    (["service", "user"], ["s6:read"], 403), ([], [], 403), (["administrator"], [], 200),
])
def test_exact_s6_read_access(client, identity, roles, permissions, status):
    response = client.get("/v1/transit/stops/search", params={"query": "Central"},
        headers={"Authorization": "Bearer " + identity.token(roles=roles, permissions=permissions)})
    assert response.status_code == status
    if status == 403: assert response.json()["error"]["code"] == "FORBIDDEN"


def test_unavailable_identity_provider_is_retryable_without_hiding_liveness(identity, monkeypatch):
    monkeypatch.setattr(identity, "available", False)
    with TestClient(main.app) as api:
        result = api.get("/v1/transit/stops/search", params={"query": "Central"},
            headers={"Authorization": "Bearer " + identity.token()})
        assert result.status_code == 503 and result.json()["error"]["retryable"]
        assert api.get("/health").status_code == 200
