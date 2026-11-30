"""Isolated S4 HTTP workflow, signed identity, provider outage and performance verification."""

import argparse
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Thread
import time
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[3]
SERVICE = ROOT / "services/parking-analytics"
sys.path[:0] = [str(SERVICE), str(SERVICE.parent)]
from shared.testing_identity import EphemeralIdentity
from benchmark import local_server_with_identity, measure
from app.locations import LocationSearch


def geocoding_fixture():
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {
        "type": "Point", "coordinates": [-79.3818, 43.6485]}, "properties": {"osm_id": 1, "osm_type": "N",
        "name": "Controlled test building", "housenumber": "100", "street": "King Street West",
        "city": "Toronto", "state": "Ontario", "country": "Canada"}}]}


@contextmanager
def provider_fixture():
    state = {"available": True, "requests": 0, "payload": geocoding_fixture()}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state["requests"] += 1
            self.send_response(200 if state["available"] else 503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(state["payload"] if state["available"] else {}).encode())
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/api/", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


async def http_workflow(url, token):
    async with httpx.AsyncClient(base_url=url, headers={"Authorization": "Bearer " + token}, timeout=5, trust_env=False) as client:
        assert (await client.get("/health")).status_code == (await client.get("/ready")).status_code == 200
        response = await client.get("/v1/parking/locations", params={"query": "100 King Street W, Toronto, ON"})
        response.raise_for_status()
        candidate = response.json()["items"][0]
        nearby = await client.get("/v1/parking/nearby", params={"location_id": candidate["location_id"]})
        nearby.raise_for_status()
        assert nearby.json()["items"] and "OpenStreetMap" in nearby.json()["attribution"]
        point = await client.get("/v1/parking/nearby", params={name: candidate[name] for name in ("latitude", "longitude")})
        point.raise_for_status()
        assert point.json()["items"] == nearby.json()["items"]
        assert point.json()["location"]["source"] == "user_selected_coordinates"
        assert point.json()["location"]["resolved_at"] is None
        facility = nearby.json()["items"][0]
        detail = await client.get("/v1/parking/facilities/" + facility["facility_id"])
        detail.raise_for_status()
        assert detail.json()["pricing"]["rates"] and detail.json()["occupancy"]["is_live"] is False
        assert detail.json()["pricing"]["source_updated_at"] is None
        assert (await client.get("/v1/parking/ingestion/status")).status_code == 200
        assert (await client.get("/v1/parking/facilities", params={"min_lat": 0, "max_lat": 1, "min_lon": 0, "max_lon": 1})).json()["items"] == []
        return candidate, nearby.json(), detail.json()


async def native_verify():
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "production_verified": False,
              "identity": "ephemeral real RSA/JWKS with the shared Authentik claim/access rules; not a live Authentik deployment",
              "geocoding": "isolated HTTP fixture; no public-provider test load", "parking_data": "simulated"}
    with EphemeralIdentity() as authority, provider_fixture() as (provider_url, provider_state), tempfile.TemporaryDirectory(prefix="s4-refinement-") as folder:
        cache_path = str(Path(folder) / "parking.sqlite")
        environment = {"PARKING_GEOCODE_URL": provider_url, "PARKING_CACHE_PATH": cache_path,
                       "PARKING_REFRESH_SECONDS": ".1", "PARKING_RETRY_MAX_SECONDS": ".3"}
        async with local_server_with_identity(authority, environment=environment) as (url, token):
            candidate, nearby, detail = await http_workflow(url, token)
            report["address_selection_nearby_details_empty_results_health_status"] = "passed"
            provider_state["available"] = False
            # Resolve on A, query a separately started B that has never seen
            # this selection, with the provider unavailable to both instances.
            second_env = {**environment, "PARKING_CACHE_PATH": str(Path(folder) / "second.sqlite")}
            async with local_server_with_identity(authority, environment=second_env) as (second_url, second_token):
                async with httpx.AsyncClient(base_url=second_url, headers={"Authorization": "Bearer " + second_token}, timeout=5, trust_env=False) as second:
                    assert (await second.get("/v1/parking/nearby", params={"location_id": candidate["location_id"]})).status_code == 404
                    result = await second.get("/v1/parking/nearby", params={name: candidate[name] for name in ("latitude", "longitude")})
                    result.raise_for_status()
                    assert [(item["facility_id"], item["distance_m"]) for item in result.json()["items"]] == [(item["facility_id"], item["distance_m"]) for item in nearby["items"]]
                    assert result.json()["location"]["resolved_at"] is None and provider_state["requests"] == 1
            report["selected_coordinates_work_on_second_instance_without_lookup"] = "passed"
            async with httpx.AsyncClient(base_url=url, headers={"Authorization": "Bearer " + token}, timeout=5, trust_env=False) as client:
                cached = await client.get("/v1/parking/locations", params={"query": "100 King Street W, Toronto, ON"})
                assert cached.json()["cached"] and cached.json()["items"][0] == candidate
                assert provider_state["requests"] == 1
                assert (await client.get("/v1/parking/nearby", params={"location_id": candidate["location_id"]})).status_code == 200
                report["known_location_and_parking_continue_during_geocoder_outage"] = "passed"
                # A load wave hits only cached selections and S4's own snapshots.
                started = time.perf_counter()
                responses = await asyncio.gather(*[client.get("/v1/parking/nearby", params={"location_id": candidate["location_id"]}) for _ in range(25)])
                assert all(response.status_code == 200 for response in responses)
                report["cached_nearby_wave"] = {"requests": 25, "successes": 25,
                    "wave_elapsed_ms": round((time.perf_counter()-started)*1000, 3), "public_provider_calls": 0}
            report["performance"] = await measure(url, token)
            assert report["performance"]["t040_local_pass"] and report["performance"]["t044_local_pass"]
    return report


async def live_geocode_verify():
    """One user-requested public-business-address smoke check, never a load test."""
    lookup = LocationSearch()
    started = time.perf_counter()
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "public_requests": 1,
              "query": "100 King Street W, Toronto, ON", "provider": lookup.endpoint}
    try:
        response = await lookup.search(report["query"])
        report.update(status="passed" if response.items else "no_match", matches=response.model_dump(mode="json"))
    except Exception as exc:
        report.update(status="unavailable", error_type=type(exc).__name__, http_status=getattr(exc, "status_code", None))
    finally:
        await lookup.close()
    report["elapsed_ms"] = round((time.perf_counter() - started)*1000, 3)
    return report


TEST_SERVER = '''import json,os,sys,threading,uvicorn
sys.path.insert(0,os.getcwd())
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  data=json.load(open('/verification/jwks.json' if self.path=='/jwks' else '/verification/geocoder.json'))
  self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(data).encode())
 def log_message(self,*args): pass
server=ThreadingHTTPServer(('127.0.0.1',9001),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
uvicorn.run('app.main:app',host='0.0.0.0',port=8080,access_log=False)
server.shutdown();server.server_close()
'''


def docker_verify():
    import jwt
    project = "scms-s4-refine-" + uuid.uuid4().hex[:10]
    password = secrets.token_hex(24)
    registry_key = secrets.token_hex(24)
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "production_verified": False,
        "identity": "isolated signed RSA/JWKS fixture, normal Authentik verifier/permissions; not an Authentik server",
        "data": "simulated parking and HTTP geocoding fixture; no public API load"}
    with EphemeralIdentity() as authority, tempfile.TemporaryDirectory(prefix=project) as folder:
        files = Path(folder)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(authority.key.public_key(), as_dict=True)
        (files / "jwks.json").write_text(json.dumps({"keys": [{**public, "kid": authority.kid, "alg": "RS256", "use": "sig"}]}))
        (files / "geocoder.json").write_text(json.dumps(geocoding_fixture()))
        (files / "server.py").write_text(TEST_SERVER)
        environment = {**authority.environment(), "JWT_JWKS_URL": "http://127.0.0.1:9001/jwks",
            "PARKING_DATABASE_URL": f"postgresql://parking:{password}@parking-postgres:5432/parking",
            "PARKING_CACHE_PATH": "/app/data/parking.sqlite", "PARKING_REFRESH_SECONDS": ".2",
            "PARKING_RETRY_MAX_SECONDS": "1", "PARKING_GEOCODE_URL": "http://127.0.0.1:9001/api/",
            "REGISTRY_URL": "http://registry:8080", "REGISTRY_API_KEY": registry_key,
            "REGISTRY_ADVERTISED_ENDPOINT": "http://parking-analytics:8080"}
        config = {"services": {
            "parking-postgres": {"image": "postgres:16-alpine", "environment": {"POSTGRES_USER": "parking", "POSTGRES_DB": "parking", "POSTGRES_PASSWORD": password},
                "healthcheck": {"test": ["CMD-SHELL", "pg_isready -U parking -d parking"], "interval": "1s", "retries": 30}},
            "registry-postgres": {"image": "postgres:16-alpine", "environment": {"POSTGRES_USER": "registry", "POSTGRES_DB": "registry", "POSTGRES_PASSWORD": password},
                "healthcheck": {"test": ["CMD-SHELL", "pg_isready -U registry -d registry"], "interval": "1s", "retries": 30}},
            "registry": {"build": {"context": str(ROOT / "service-registry")},
                "environment": {"REGISTRY_DATABASE_URL": f"postgresql://registry:{password}@registry-postgres:5432/registry", "REGISTRY_API_KEY": registry_key},
                "ports": ["127.0.0.1::8080"], "depends_on": {"registry-postgres": {"condition": "service_healthy"}},
                "volumes": [str(ROOT / "service-registry/tests") + ":/tests:ro"]},
            "parking-analytics": {"build": {"context": str(ROOT / "services"), "dockerfile": "parking-analytics/Dockerfile"},
                "environment": environment, "ports": ["127.0.0.1::8080"], "command": ["python", "/verification/server.py"],
                "volumes": [str(files) + ":/verification:ro", "parking-cache:/app/data"],
                "depends_on": {"parking-postgres": {"condition": "service_healthy"}, "registry": {"condition": "service_started"}}}},
            "volumes": {"parking-cache": {}}}
        path = files / "compose.json"
        path.write_text(json.dumps(config))
        command = ["docker", "compose", "-p", project, "-f", str(path)]
        def compose(*args, capture=False):
            return subprocess.run([*command, *args], cwd=ROOT, check=True, text=True, stdout=subprocess.PIPE if capture else None).stdout
        def address(service):
            return "http://" + compose("port", service, "8080", capture=True).strip()
        def wait_for(predicate, message, timeout=60):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    if predicate(): return
                except httpx.HTTPError: pass
                time.sleep(.1)
            raise TimeoutError(message)
        try:
            compose("up", "--build", "-d", "parking-analytics")
            url, registry = address("parking-analytics"), address("registry")
            with httpx.Client(timeout=5, trust_env=False) as client:
                wait_for(lambda: client.get(url + "/health").status_code == 200, "S4 startup failed")
                # Startup must initialize the schema before any importer runs.
                check_schema = "import os,psycopg; c=psycopg.connect(os.environ['PARKING_DATABASE_URL']); assert c.execute(\"SELECT count(*) FROM parking_datasets\").fetchone()==(0,);c.close()"
                compose("exec", "-T", "parking-analytics", "python", "-c", check_schema)
                assert client.get(url + "/ready").status_code == 503
                compose("exec", "-T", "parking-analytics", "python", "tools/import_dataset.py", "--seed-demo")
                wait_for(lambda: client.get(url + "/ready").status_code == 200, "S4 seeded catalog failed")
                token = authority.token(roles=["service"], permissions=["s4:read", "parking:estimate"])
                headers = {"Authorization": "Bearer " + token}
                assert client.get(url + "/v1/parking/ingestion/status").status_code == 401
                asyncio.run(http_workflow(url, token))
                report["schema_startup_address_workflow_health_permissions"] = "passed"
                def instances():
                    response = client.get(registry + "/v1/services/parking-analytics")
                    return response.json().get("instances", []) if response.status_code == 200 else []
                wait_for(lambda: len(instances()) == 1, "S4 registration missing")
                initial = instances()[0]
                wait_for(lambda: any(item["instance_id"] == initial["instance_id"] and item["last_heartbeat_at"] > initial["last_heartbeat_at"] for item in instances()), "S4 heartbeat missing", 15)
                report["registration_and_heartbeat"] = "passed"
                report["performance"] = asyncio.run(measure(url, token))
                assert report["performance"]["t040_local_pass"] and report["performance"]["t044_local_pass"]
                baseline = client.get(url + "/v1/parking/facilities/demo-central", headers=headers).json()
                compose("stop", "--timeout", "5", "parking-postgres")
                wait_for(lambda: not any(client.get(url + "/v1/parking/ingestion/status", headers=headers).json()["sources"].values()), "SQL outage not detected", 20)
                compose("restart", "--timeout", "5", "parking-analytics")
                # Docker can allocate a different ephemeral published port on restart.
                url = address("parking-analytics")
                wait_for(lambda: client.get(url + "/ready").status_code == 200, "Persisted S4 fallback failed", 30)
                fallback = client.get(url + "/v1/parking/facilities/demo-central", headers=headers).json()
                for name in ("facility", "pricing", "occupancy"):
                    assert fallback[name] == baseline[name]
                assert fallback["availability_status"] == "unknown"
                report["postgres_outage_restart_preserves_catalog_rates_occupancy_and_dates"] = "passed"
                compose("start", "parking-postgres")
                wait_for(lambda: all(client.get(url + "/v1/parking/ingestion/status", headers=headers).json()["sources"].values()), "S4 SQL recovery failed", 30)
                report["postgres_reconnect"] = "passed"
                check = "import os,pytest; os.environ['TEST_REGISTRY_DATABASE_URL']=os.environ['REGISTRY_DATABASE_URL']; raise SystemExit(pytest.main(['/tests','-q','-p','no:cacheprovider']))"
                report["registry_regression"] = compose("exec", "-T", "registry", "python", "-c", check, capture=True).strip()
        except Exception:
            try:
                logs = compose("logs", "--no-color", "--tail", "30", "parking-analytics", "registry", capture=True)
                print(logs.replace(password, "<redacted>").replace(registry_key, "<redacted>"))
            except Exception: pass
            raise
        finally:
            compose("down", "--volumes", "--remove-orphans", "--timeout", "5")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true")
    parser.add_argument("--live-geocode", action="store_true", help="One public business-address lookup; no load")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.docker and args.live_geocode:
        parser.error("Choose Docker fixtures or the single live lookup")
    report = docker_verify() if args.docker else asyncio.run(live_geocode_verify() if args.live_geocode else native_verify())
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
