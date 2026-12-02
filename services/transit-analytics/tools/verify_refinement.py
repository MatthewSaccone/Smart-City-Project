"""Isolated S6 HTTP/Docker workflow, persistence outage and measured acceptance load."""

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

SERVICE = Path(__file__).resolve().parents[1]
ROOT = SERVICE.parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE.parent)]
from app.locations import LocationSearch
from benchmark import AREA, ARRIVALS, local_server_with_identity, measure
from shared.testing_identity import EphemeralIdentity


def geocoding_fixture():
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {
        "type": "Point", "coordinates": [-81.2737, 43.0096]}, "properties": {"osm_id": 1,
        "osm_type": "N", "name": "Controlled transit destination", "street": "King Street",
        "city": "London", "state": "Ontario", "country": "Canada"}}]}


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
        server.shutdown(); server.server_close(); thread.join(timeout=2)


async def workflow(url, token):
    async with httpx.AsyncClient(base_url=url, timeout=5, trust_env=False, headers={"Authorization": "Bearer " + token}) as client:
        assert (await client.get("/health")).status_code == (await client.get("/ready")).status_code == 200
        stops = await client.get("/v1/transit/stops/search", params={"query": "Central Station"})
        stops.raise_for_status()
        stop = stops.json()["items"][0]
        assert stop["distance_m"] is None and stop["serving_routes"]
        routes = await client.get("/v1/transit/routes/search", params={"query": "5"})
        assert routes.json()["items"][0]["short_name"] == "5"
        served = await client.get("/v1/transit/routes/" + routes.json()["items"][0]["route_id"] + "/stops")
        assert stop["stop_id"] in {item["stop_id"] for item in served.json()["items"]}
        locations = await client.get("/v1/transit/locations", params={"query": "King Street, London, Ontario"})
        locations.raise_for_status()
        assert locations.json()["requires_selection"]
        location = locations.json()["items"][0]
        nearby = await client.get("/v1/transit/nearby", params={"location_id": location["location_id"], "radius_m": 1500})
        nearby.raise_for_status()
        assert any(item["stop_id"] == stop["stop_id"] for item in nearby.json()["items"])
        point = await client.get("/v1/transit/nearby", params={"latitude": location["latitude"], "longitude": location["longitude"], "radius_m": 1500})
        point.raise_for_status()
        assert point.json()["items"] == nearby.json()["items"]
        assert point.json()["location"]["source"] == "user_selected_coordinates"
        assert point.json()["location"]["resolved_at"] is None
        assert (await client.get("/v1/transit/stops", params={**AREA, "latitude": 0, "longitude": 0})).json()["items"] == []
        arrivals = await client.get(ARRIVALS)
        arrivals.raise_for_status()
        result = arrivals.json()
        assert result["items"] and result["provenance"]["data_status"] == "simulated"
        assert result["provenance"]["is_live"] is False
        assert all(event["basis"] == "schedule" and event["estimated_at"] is None
            for item in result["items"] for event in (item["arrival"], item["departure"]) if event)
        for path in ("delays", "disruptions", "occupancy"):
            response = await client.get("/v1/transit/" + path, params={"route_id": "route-5"})
            response.raise_for_status()
            assert not response.json()["provenance"]["is_live"]
            assert response.json()["coverage_status"] == "partial"
        return location, result


async def native_verify():
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "production_verified": False,
        "identity": "temporary real RSA/JWKS with existing shared Authentik role/scope checks; not an Authentik login",
        "data": "simulated timetable/historical observations and controlled HTTP geocoding; no public provider load"}
    with EphemeralIdentity() as authority, provider_fixture() as (provider, state), tempfile.TemporaryDirectory(prefix="scms-s6-refinement-") as directory:
        folder = Path(directory)
        originals = {}
        for kind in ("schedule", "live"):
            originals[kind] = (SERVICE / "app/fixtures" / (kind + ".json")).read_bytes()
            (folder / (kind + ".json")).write_bytes(originals[kind])
        env = {"TRANSIT_SCHEDULE_FILE": str(folder / "schedule.json"), "TRANSIT_LIVE_FILE": str(folder / "live.json"),
            "TRANSIT_DATABASE_PATH": str(folder / "transit.sqlite"), "TRANSIT_REFRESH_SECONDS": ".1", "TRANSIT_GEOCODE_URL": provider}
        token = authority.token(roles=["service"], permissions=["s6:read"])
        async with local_server_with_identity(authority, environment=env) as url:
            location, baseline = await workflow(url, token)
            report["name_route_address_nearby_arrivals_and_optional_updates"] = "passed"
            state["available"] = False
            # A location selected through A must also work on B without a
            # shared candidate cache, another lookup or a fabricated timestamp.
            second_env = {**env, "TRANSIT_DATABASE_PATH": str(folder / "second.sqlite")}
            async with local_server_with_identity(authority, environment=second_env) as second_url:
                async with httpx.AsyncClient(base_url=second_url, headers={"Authorization": "Bearer " + token}, timeout=5, trust_env=False) as second:
                    assert (await second.get("/v1/transit/nearby", params={"location_id": location["location_id"]})).status_code == 404
                    result = await second.get("/v1/transit/nearby", params={"latitude": location["latitude"], "longitude": location["longitude"], "radius_m": 1500})
                    result.raise_for_status()
                    assert any(item["stop_id"] == "stop-102" for item in result.json()["items"])
                    assert result.json()["location"]["resolved_at"] is None and state["requests"] == 1
            report["selected_coordinates_work_on_second_instance_without_lookup"] = "passed"
            async with httpx.AsyncClient(base_url=url, headers={"Authorization": "Bearer " + token}, timeout=5, trust_env=False) as client:
                cached = (await client.get("/v1/transit/locations", params={"query": "King Street, London, Ontario"})).json()
                assert cached["cached"] and cached["items"][0] == location and state["requests"] == 1
                started = time.perf_counter()
                wave = await asyncio.gather(*[client.get("/v1/transit/nearby", params={"location_id": location["location_id"]}) for _ in range(50)])
                assert all(response.status_code == 200 for response in wave)
                report["cached_nearby_wave"] = {"requests": 50, "successes": 50,
                    "wave_elapsed_ms": round((time.perf_counter()-started)*1000, 3), "public_provider_calls": 0}
                report["cached_destinations_continue_during_geocoder_outage"] = "passed"
                assert (await client.get("/v1/transit/stops/search", params={"query": "Central"})).status_code == 200
            report["performance"] = await measure(url, token=token, refresh_seconds=.1)
            assert report["performance"]["t055_local_pass"] and report["performance"]["t061_local_pass"]
            # Windows can briefly deny deletion while the refresh worker reads.
            # Retry only these two disposable test-owned files, with a deadline.
            for kind in ("schedule", "live"):
                for attempt in range(50):
                    try:
                        (folder / (kind + ".json")).unlink()
                        break
                    except PermissionError:
                        if attempt == 49: raise
                        await asyncio.sleep(.05)
            await asyncio.sleep(.25)
            async with httpx.AsyncClient(timeout=5, trust_env=False) as probe:
                assert (await probe.get(url + "/ready")).status_code == 200
        async with local_server_with_identity(authority, environment=env) as restarted:
            async with httpx.AsyncClient(base_url=restarted, timeout=5, trust_env=False, headers={"Authorization": "Bearer " + token}) as client:
                result = (await client.get(ARRIVALS, params={"start_at": baseline["as_of"]})).json()
                assert result["items"] and result["provenance"]["service_updated_at"] == baseline["provenance"]["service_updated_at"]
                assert result["provenance"]["last_live_update_at"] == baseline["provenance"]["last_live_update_at"]
                assert all(event["estimated_at"] is None for row in result["items"] for event in (row["arrival"], row["departure"]) if event)
                report["missing_source_files_restart_retains_schedule_and_original_dates"] = "passed"
                recovered = json.loads(originals["schedule"])
                recovered["stops"][0]["name"] = "Controlled recovered station"
                (folder / "schedule.json").write_text(json.dumps(recovered))
                (folder / "live.json").write_bytes(originals["live"])
                for _ in range(100):
                    found = await client.get("/v1/transit/stops/search", params={"query": "Controlled recovered"})
                    if found.json()["items"]: break
                    await asyncio.sleep(.1)
                else: raise AssertionError("S6 source recovery failed")
                report["source_recovery"] = "passed"
    return report


async def live_geocode_verify():
    lookup = LocationSearch()
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "public_requests": 1,
        "query": "100 King Street W, Toronto, ON", "provider": lookup.endpoint}
    started = time.perf_counter()
    try:
        result = await lookup.search(report["query"])
        report.update(status="passed" if result.items else "no_match", matches=result.model_dump(mode="json"))
    except Exception as exc:
        report.update(status="unavailable", error_type=type(exc).__name__, http_status=getattr(exc, "status_code", None))
    finally:
        await lookup.close()
    report["elapsed_ms"] = round((time.perf_counter()-started)*1000, 3)
    return report


TEST_SERVER = '''import json,os,sys,threading,uvicorn
sys.path.insert(0,os.getcwd())
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  data=json.load(open('/verification/jwks.json' if self.path=='/jwks' else '/verification/geocoder.json'))
  self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(data).encode())
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',9001),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
uvicorn.run('app.main:app',host='0.0.0.0',port=8080,access_log=False)
server.shutdown();server.server_close()
'''


def docker_verify():
    import jwt
    project = "scms-s6-refine-" + uuid.uuid4().hex[:10]
    password, key = secrets.token_hex(24), secrets.token_hex(24)
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "production_verified": False,
        "identity": "isolated temporary RSA/JWKS, normal shared verifier and s6:read; not an Authentik deployment",
        "data": "simulated schedules/observations and local HTTP geocoder fixture; no public provider load"}
    with EphemeralIdentity() as authority, tempfile.TemporaryDirectory(prefix=project) as directory:
        folder = Path(directory)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(authority.key.public_key(), as_dict=True)
        (folder / "jwks.json").write_text(json.dumps({"keys": [{**public, "kid": authority.kid, "alg": "RS256", "use": "sig"}]}))
        (folder / "geocoder.json").write_text(json.dumps(geocoding_fixture()))
        (folder / "server.py").write_text(TEST_SERVER)
        env = {**authority.environment(), "JWT_JWKS_URL": "http://127.0.0.1:9001/jwks",
            "TRANSIT_DATABASE_PATH": "/app/data/transit.sqlite", "TRANSIT_REFRESH_SECONDS": ".2",
            "TRANSIT_GEOCODE_URL": "http://127.0.0.1:9001/api/", "REGISTRY_URL": "http://registry:8080",
            "REGISTRY_API_KEY": key, "REGISTRY_ADVERTISED_ENDPOINT": "http://transit-analytics:8080"}
        config = {"services": {
            "registry-postgres": {"image": "postgres:16-alpine", "environment": {
                "POSTGRES_USER": "registry", "POSTGRES_DB": "registry", "POSTGRES_PASSWORD": password},
                "healthcheck": {"test": ["CMD-SHELL", "pg_isready -U registry -d registry"], "interval": "1s", "retries": 30}},
            "registry": {"build": {"context": str(ROOT / "service-registry")},
                "environment": {"REGISTRY_DATABASE_URL": f"postgresql://registry:{password}@registry-postgres:5432/registry", "REGISTRY_API_KEY": key},
                "ports": ["127.0.0.1::8080"], "depends_on": {"registry-postgres": {"condition": "service_healthy"}},
                "volumes": [str(ROOT / "service-registry/tests") + ":/tests:ro"]},
            "transit-analytics": {"build": {"context": str(ROOT / "services"), "dockerfile": "transit-analytics/Dockerfile"},
                "environment": env, "ports": ["127.0.0.1::8080"], "command": ["python", "/verification/server.py"],
                "volumes": [str(folder) + ":/verification:ro", "transit-cache:/app/data"],
                "depends_on": {"registry": {"condition": "service_started"}}}}, "volumes": {"transit-cache": {}}}
        path = folder / "compose.json"
        path.write_text(json.dumps(config))
        command = ["docker", "compose", "-p", project, "-f", str(path)]
        def compose(*args, capture=False):
            return subprocess.run([*command, *args], cwd=ROOT, check=True, text=True,
                stdout=subprocess.PIPE if capture else None).stdout
        def address(service):
            return "http://" + compose("port", service, "8080", capture=True).strip()
        def wait_for(predicate, message, timeout=40):
            deadline = time.monotonic()+timeout
            while time.monotonic() < deadline:
                try:
                    if predicate(): return
                except httpx.HTTPError: pass
                time.sleep(.1)
            raise TimeoutError(message)
        try:
            compose("up", "--build", "-d", "transit-analytics")
            url, registry = address("transit-analytics"), address("registry")
            with httpx.Client(timeout=5, trust_env=False) as client:
                wait_for(lambda: client.get(url + "/ready").status_code == 200, "S6 did not become ready")
                token = authority.token(roles=["service"], permissions=["s6:read"])
                headers = {"Authorization": "Bearer " + token}
                assert client.get(url + ARRIVALS).status_code == 401
                _, baseline = asyncio.run(workflow(url, token))
                report["all_endpoints_natural_discovery_auth_health"] = "passed"
                schema = "import sqlite3; c=sqlite3.connect('/app/data/transit.sqlite'); assert c.execute('SELECT count(*) FROM transit_datasets').fetchone()==(2,); c.close()"
                compose("exec", "-T", "transit-analytics", "python", "-c", schema)
                report["sqlite_schema_and_both_snapshots_initialized"] = "passed"
                def instances():
                    response = client.get(registry + "/v1/services/transit-analytics")
                    return response.json().get("instances", []) if response.status_code == 200 else []
                wait_for(lambda: len(instances()) == 1, "S6 registry registration missing")
                initial = instances()[0]
                wait_for(lambda: any(item["instance_id"] == initial["instance_id"] and item["last_heartbeat_at"] > initial["last_heartbeat_at"] for item in instances()), "S6 heartbeat missing", 15)
                report["registration_and_heartbeat"] = "passed"
                report["performance"] = asyncio.run(measure(url, token=token, refresh_seconds=.2))
                assert report["performance"]["t055_local_pass"] and report["performance"]["t061_local_pass"]
                # Container-image copies only: no host data file is moved.
                outage = "from pathlib import Path; r=Path('/app/app/fixtures'); [(r/(k+'.json')).rename(r/(k+'.offline')) for k in ('schedule','live')]"
                compose("exec", "-T", "transit-analytics", "python", "-c", outage)
                compose("restart", "--timeout", "5", "transit-analytics")
                url = address("transit-analytics")
                wait_for(lambda: client.get(url + "/ready").status_code == 200, "S6 retained schedule restart failed")
                fallback = client.get(url + ARRIVALS, params={"start_at": baseline["as_of"]}, headers=headers).json()
                assert fallback["provenance"]["service_updated_at"] == baseline["provenance"]["service_updated_at"]
                assert fallback["provenance"]["last_live_update_at"] == baseline["provenance"]["last_live_update_at"]
                assert fallback["items"] and not fallback["provenance"]["is_live"]
                assert all(event["basis"] == "schedule" for row in fallback["items"] for event in (row["arrival"], row["departure"]) if event)
                report["source_outage_restart_preserves_schedule_original_timestamps_and_fallback"] = "passed"
                recovery = "from pathlib import Path; import json; r=Path('/app/app/fixtures'); [(r/(k+'.offline')).rename(r/(k+'.json')) for k in ('schedule','live')]; p=r/'schedule.json'; d=json.loads(p.read_text()); d['stops'][0]['name']='Controlled recovered station'; p.write_text(json.dumps(d))"
                compose("exec", "-T", "transit-analytics", "python", "-c", recovery)
                wait_for(lambda: bool(client.get(url + "/v1/transit/stops/search", params={"query": "Controlled recovered"}, headers=headers).json().get("items")), "S6 source recovery failed")
                report["source_recovery"] = "passed"
                wait_for(lambda: len(instances()) == 1, "Recovered S6 registration missing")
                compose("stop", "--timeout", "5", "transit-analytics")
                wait_for(lambda: not instances(), "S6 did not deregister on shutdown", 3)
                report["graceful_deregistration"] = "passed"
                check = "import os,pytest;os.environ['TEST_REGISTRY_DATABASE_URL']=os.environ['REGISTRY_DATABASE_URL'];raise SystemExit(pytest.main(['/tests','-q','-p','no:cacheprovider']))"
                report["registry_regression"] = compose("exec", "-T", "registry", "python", "-c", check, capture=True).strip()
        except Exception:
            try:
                logs = compose("logs", "--tail", "25", "--no-color", "transit-analytics", "registry", capture=True)
                print(logs.replace(password, "<redacted>").replace(key, "<redacted>"))
            except Exception: pass
            raise
        finally:
            compose("down", "--volumes", "--remove-orphans", "--timeout", "5")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--docker", action="store_true")
    mode.add_argument("--live-geocode", action="store_true", help="One public business-address lookup, no load")
    parser.add_argument("--output")
    args = parser.parse_args()
    report = docker_verify() if args.docker else asyncio.run(live_geocode_verify() if args.live_geocode else native_verify())
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
