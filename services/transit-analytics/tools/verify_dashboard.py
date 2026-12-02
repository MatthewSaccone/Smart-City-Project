"""Real S6 Chrome/Next workflow with isolated signed cookies and controlled sources."""

import argparse
import asyncio
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, time as day_time
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

import httpx
from websockets.sync.client import connect

from verify_refinement import ROOT, SERVICE, provider_fixture, geocoding_fixture
from benchmark import local_server_with_identity, ARRIVALS
from shared.testing_identity import EphemeralIdentity


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def background(command, log_path, *, env=None, cwd=ROOT):
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            yield process
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                else:
                    process.terminate()
                process.wait(timeout=10)


def wait_for(predicate, label, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except (httpx.HTTPError, FileNotFoundError, json.JSONDecodeError):
            pass
        time.sleep(.05)
    raise TimeoutError(label)


class DevTools:
    def __init__(self, url):
        self.connection = connect(url, max_size=10_000_000, open_timeout=10)
        self.socket = self.connection.__enter__()
        self.sequence = 0
        self.exceptions = []

    def call(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps({"id": self.sequence, "method": method, "params": params}))
        while True:
            reply = json.loads(self.socket.recv(timeout=30))
            if reply.get("method") == "Runtime.exceptionThrown":
                self.exceptions.append(reply["params"]["exceptionDetails"].get("text", "Browser error"))
            if reply.get("id") == self.sequence:
                if "error" in reply:
                    raise RuntimeError(reply["error"]["message"])
                return reply.get("result", {})

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError("Browser evaluation failed: " + result["exceptionDetails"].get("text", "unknown"))
        return result.get("result", {}).get("value")

    def text(self):
        return self.evaluate("document.body.innerText") or ""

    def idle(self):
        return self.evaluate('document.querySelector("[aria-busy]")?.getAttribute("aria-busy") === "false"')

    def search(self, query):
        self.evaluate('document.getElementById("transit-query").focus(); document.getElementById("transit-query").select()')
        self.call("Input.insertText", text=query)
        self.evaluate('document.getElementById("transit-query").form.requestSubmit()')
        wait_for(lambda: self.idle(), "Address search never finished")

    def key(self, key, code, virtual):
        self.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=code, windowsVirtualKeyCode=virtual)
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=virtual)


def select(dev, label, value):
    dev.evaluate('(()=>{const el=Array.from(document.querySelectorAll("select")).find(e=>e.labels[0]?.textContent.includes(' +
        json.dumps(label) + '));el.value=' + json.dumps(value) + ';el.dispatchEvent(new Event("change",{bubbles:true}));})()')


def click(dev, text):
    dev.evaluate('Array.from(document.querySelectorAll("button")).find(e=>e.textContent===' + json.dumps(text) + ').click()')


def publish_fresh_controlled_input(folder):
    """Positive live-path test data only; never modifies checked-in or operator data."""
    schedule = json.loads((SERVICE / "app/fixtures/schedule.json").read_text())
    now = datetime.now(timezone.utc)
    options = []
    for day in (now.date(), (now + timedelta(days=1)).date()):
        midnight = datetime.combine(day, day_time(), tzinfo=timezone.utc)
        for trip in schedule["trips"]:
            if trip["route_id"] != "route-5": continue
            for stop_time in trip["stop_times"]:
                if stop_time["stop_id"] != "stop-102" or stop_time["arrival_seconds"] is None: continue
                at = midnight + timedelta(seconds=stop_time["arrival_seconds"])
                if now + timedelta(minutes=1) <= at < now + timedelta(minutes=40):
                    options.append((at, day, trip, stop_time, midnight))
    if not options: raise AssertionError("No fixture trip fits the controlled browser window")
    _, day, trip, stop_time, midnight = min(options, key=lambda item: item[0])
    stamp = (now - timedelta(seconds=5)).isoformat()
    schedule.update(simulated=False, source="controlled_browser_test_schedule")
    live = {"schedule_version": schedule["version"], "source": "controlled_browser_test_updates", "simulated": False,
        "source_updated_at": stamp, "trips": {"updated_at": stamp, "coverage_status": "partial", "items": [{
            "trip_id": trip["trip_id"], "stop_id": "stop-102", "service_date": day.isoformat(), "vehicle_id": "controlled-test-vehicle",
            "updated_at": stamp, "arrival_estimated_at": (midnight + timedelta(seconds=stop_time["arrival_seconds"]+180)).isoformat(),
            "departure_estimated_at": (midnight + timedelta(seconds=stop_time["departure_seconds"]+180)).isoformat() if stop_time["departure_seconds"] is not None else None}]}}
    (folder / "schedule.json").write_text(json.dumps(schedule))
    (folder / "live.json").write_text(json.dumps(live))


def run_browser(args, url, transit_url, authority, provider, folder):
    browser = args.browser or shutil.which("google-chrome") or shutil.which("chromium")
    if not browser:
        for candidate in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
            if Path(candidate).exists(): browser = candidate; break
    if not browser: raise RuntimeError("Install Chrome/Chromium or supply --browser PATH")
    profile = folder / "browser-profile"
    command = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--disable-background-networking", "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank"]
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "browser": str(browser),
        "identity": "temporary signed RSA/JWKS cookie through the existing session helper; Authentik login/refresh not tested",
        "data": "simulated timetable plus explicit isolated controlled live-path test; no operator data or public geocoder calls", "checks": []}
    token = authority.token()
    with background(command, folder / "browser.log"), httpx.Client(timeout=10, trust_env=False) as client:
        port = int(wait_for(lambda: (profile / "DevToolsActivePort").read_text().splitlines()[0], "Browser startup failed"))
        target = client.get(f"http://127.0.0.1:{port}/json/list").json()[0]
        dev = DevTools(target["webSocketDebuggerUrl"])
        try:
            dev.call("Runtime.enable"); dev.call("Network.enable"); dev.call("Page.enable")
            dev.call("Page.navigate", url=url + "/services/transit-analytics")
            dev.call("Page.bringToFront")
            wait_for(lambda: dev.evaluate('document.getElementById("transit-query") !== null') and dev.idle(), "Transit page did not load", 90)
            wait_for(lambda: dev.evaluate('Object.keys(document.getElementById("transit-query")).some(k=>k.startsWith("__reactProps") && typeof document.getElementById("transit-query")[k].onChange === "function")'), "Transit form did not hydrate")
            dev.search("Station")
            wait_for(lambda: "Sign in with Authentik using the link above" in dev.text(), "Anonymous flow did not request sign-in")
            assert dev.call("Network.setCookie", name="sc_access", value=token, url=url, httpOnly=True, sameSite="Lax")["success"]
            assert "sc_access" not in dev.evaluate("document.cookie") and token not in dev.text()
            report["checks"].append("anonymous sign-in error and HTTP-only cookie; token never exposed")
            dev.search("Station")
            wait_for(lambda: dev.evaluate('document.querySelectorAll("button[aria-label^=\'View arrivals\']").length === 2'), "Ambiguous stop-name matches missing")
            assert dev.evaluate('document.getElementById("transit-board") === null')
            dev.evaluate('document.querySelector("button[aria-label=\'View arrivals for Central Station\']").focus()')
            assert dev.evaluate('document.activeElement.getAttribute("aria-label")') == "View arrivals for Central Station"
            dev.key(" ", "Space", 32)
            wait_for(lambda: dev.idle() and "Scheduled arrival:" in dev.text(), "Scheduled arrivals did not load")
            assert "Simulated demonstration data" in dev.text() and "Choose one route above" in dev.text()
            assert dev.evaluate('document.activeElement.getAttribute("aria-labelledby")') == "transit-board"
            select(dev, "Serving route", "route-5")
            assert dev.evaluate('document.getElementById("transit-board") === null')
            click(dev, "Refresh arrivals")
            wait_for(lambda: dev.idle() and "Passenger count: unknown" in dev.text(), "Scoped occupancy did not load")
            assert "Current passenger occupancy is unknown" in dev.text() and "cancellation" in dev.text()
            assert "Partial coverage:" in dev.text() and "Last live observation:" in dev.text()
            report["checks"].append("stop-name ambiguity, keyboard selection, schedules, dates, cancellations and honest unknown occupancy")
            click(dev, "Back to stops")
            assert dev.evaluate('document.activeElement.getAttribute("aria-label")') == "View arrivals for Central Station"
            select(dev, "Transport mode", "bus")
            dev.search("Central Station")
            dev.evaluate('document.querySelector("button[aria-label=\'View arrivals for Central Station\']").click()')
            wait_for(lambda: dev.idle() and dev.evaluate('document.getElementById("transit-board") !== null'), "Filtered stop board failed")
            assert "Route not supplied" not in dev.text()
            assert dev.evaluate('Array.from(document.querySelectorAll("select")).find(e=>e.labels[0]?.textContent.includes("Serving route")).querySelector("option[value=route-12]") !== null')
            report["checks"].append("mode-filtered discovery retains all serving-route names for the arrival board")
            select(dev, "Search by", "routes")
            dev.search("5")
            dev.evaluate('document.querySelector("button[aria-label=\'View stops for route 5\']").click()')
            wait_for(lambda: dev.idle() and "Stops served by route 5" in dev.text(), "Route-to-stop selection failed")
            assert "West Terminal" in dev.text() and "Central Station" in dev.text()
            report["checks"].append("route number to advertised stops without manual IDs")
            select(dev, "Search by", "address")
            dev.search("King Street, London, Ontario")
            assert dev.evaluate('document.querySelectorAll("input[type=radio]").length') == 2
            assert dev.evaluate('document.querySelectorAll("input[type=radio]:checked").length') == 0
            assert not dev.evaluate('document.querySelector("input[type=radio]").form.checkValidity()')
            dev.evaluate('document.querySelector("input[type=radio]").focus()')
            dev.key(" ", "Space", 32)
            dev.evaluate('document.querySelector("input[type=radio]").form.requestSubmit()')
            wait_for(lambda: dev.idle() and "metres away" in dev.text(), "Address-to-stop search failed")
            dev.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
            assert dev.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile horizontal overflow"
            assert dev.evaluate('Array.from(document.querySelectorAll("input,select")).every(e=>e.labels?.length)')
            assert dev.evaluate('document.querySelector("[aria-live=polite]") !== null')
            if args.screenshot:
                Path(args.screenshot).write_bytes(base64.b64decode(dev.call("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"]))
            report["checks"].append("address ambiguity, required explicit radio selection, nearby distances, labels and 390px layout")
            provider["available"] = False
            dev.search("Different address, London, Ontario")
            if "Location lookup is busy" in dev.text():
                time.sleep(1.2); dev.search("Different address, London, Ontario")
            wait_for(lambda: "temporarily busy" in dev.text(), "Provider outage message missing")
            assert dev.evaluate('document.querySelector("[role=alert]") !== null')
            dev.search("King Street, London, Ontario")
            assert "cached matches retain their original lookup time" in dev.text()
            report["checks"].append("provider outage error and unchanged cached location fallback")
            # Positive live/freshness UI behavior uses declared, isolated control inputs.
            publish_fresh_controlled_input(folder)
            wait_for(lambda: client.get(transit_url + ARRIVALS, params={"route_id": "route-5"},
                headers={"Authorization": "Bearer " + token}).json().get("provenance", {}).get("is_live"), "Controlled live overlay failed")
            select(dev, "Search by", "stops")
            dev.search("Central Station")
            dev.evaluate('document.querySelector("button[aria-label=\'View arrivals for Central Station\']").click()')
            wait_for(lambda: dev.idle() and "Estimated arrival:" in dev.text(), "Fresh estimate was not displayed")
            assert dev.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile board overflow"
            assert "Current disruption status is unknown; the timetable remains available" in dev.text()
            dev.evaluate('window.__testOriginalNow=Date.now;Date.now=()=>window.__testOriginalNow()+120000')
            wait_for(lambda: "Outdated live information" in dev.text() and "Estimated arrival:" not in dev.text(), "Displayed estimate did not age into schedule fallback", 5)
            assert "Previous estimate is outdated" in dev.text()
            dev.evaluate('Date.now=window.__testOriginalNow')
            report["checks"].append("controlled fresh estimates age into displayed schedule fallback; optional alert outage preserves arrivals")
            # Exercise the real server handler with malformed and unauthorized requests.
            api = url + "/api/transit"
            headers = {"Origin": url, "Cookie": "sc_access=" + token}
            for body, status in (({"action": "other"}, 400), ({"action": "arrivals", "stop_id": ".."}, 422),
                ({"action": "arrivals", "stop_id": "unknown"}, 404), ({"action": "stopNames", "query": "Central", "url": "https://wrong.example"}, 422),
                ({"action": "nearby", "location_id": "loc_"+"a"*24, "radius_m": 20001}, 422),
                ({"action": "nearby", "latitude": True, "longitude": 0}, 422),
                ({"action": "nearby", "latitude": 0}, 422),
                ({"action": "nearby", "latitude": 0, "longitude": 0, "location_id": "loc_"+"a"*24}, 422),
                ({"action": "arrivals", "stop_id": "stop-102", "start_at": "2026-11-22T12:00:00"}, 422)):
                response = client.post(api, json=body, headers=headers)
                assert response.status_code == status, (response.status_code, status)
                assert response.headers["Cache-Control"] == "no-store"
            assert client.post(api, content="x"*4097, headers=headers).status_code == 413
            assert client.post(api, content="{broken", headers=headers).status_code == 400
            assert client.post(api, json={"action": "stopNames", "query": "Central"}, headers={**headers, "Origin": "https://wrong.example"}).status_code == 403
            denied = authority.token(roles=["service"], permissions=[])
            assert client.post(api, json={"action": "stopNames", "query": "Central"}, headers={"Origin": url, "Cookie": "sc_access="+denied}).status_code == 403
            expired = authority.token(exp=int((datetime.now(timezone.utc)-timedelta(minutes=1)).timestamp()))
            assert client.post(api, json={"action": "stopNames", "query": "Central"}, headers={"Origin": url, "Cookie": "sc_access="+expired}).status_code == 401
            report["checks"].append("BFF action/origin/size/ID/time validation, no-store, roles and expired JWT")
            calls = provider["requests"]
            point = {"label": "Controlled London map point", "latitude": 43.0096, "longitude": -81.2737}
            dev.evaluate("sessionStorage.setItem('city-place', " + json.dumps(json.dumps(point)) + "); true")
            dev.call("Page.navigate", url=url + "/services/transit-analytics")
            wait_for(lambda: "Use map location for transit" in dev.text(), "Selected map location was not offered")
            click(dev, "Use map location for transit")
            wait_for(lambda: dev.evaluate("document.querySelector('input[value=\"map-selection\"]')?.checked"), "Map point was not explicitly selected")
            click(dev, "Find nearby stops")
            wait_for(lambda: "Choose a nearby stop" in dev.text() and dev.idle(), "Map-based transit search failed")
            assert "Central Station" in dev.text() and provider["requests"] == calls
            report["checks"].append("existing map selection reuses coordinates without another geocoder lookup or replica-local ID")
            report["frontend_mode"] = "production" if args.production else "development"
            assert not dev.exceptions, dev.exceptions
            report.update(passed=True, uncaught_browser_exceptions=dev.exceptions, provider_requests=provider["requests"])
        except Exception:
            (SERVICE / ".refinement-browser.log").write_text(dev.text()[-8000:], encoding="utf-8")
            raise
        finally:
            dev.connection.__exit__(None, None, None)
    return report


async def main(args):
    node = shutil.which("node")
    if not node or not (ROOT / "frontend/node_modules/next/dist/bin/next").exists(): raise RuntimeError("Run npm ci in frontend first")
    with EphemeralIdentity() as authority, provider_fixture() as (provider_url, provider), tempfile.TemporaryDirectory(prefix="scms-s6-browser-") as directory:
        folder = Path(directory)
        for kind in ("schedule", "live"):
            (folder / (kind + ".json")).write_bytes((SERVICE / "app/fixtures" / (kind + ".json")).read_bytes())
        second = geocoding_fixture()["features"][0]
        second["properties"].update(osm_id=2, city="Toronto")
        second["geometry"]["coordinates"] = [-79.38, 43.65]
        provider["payload"]["features"].append(second)
        environment = {"TRANSIT_GEOCODE_URL": provider_url, "TRANSIT_SCHEDULE_FILE": str(folder / "schedule.json"),
            "TRANSIT_LIVE_FILE": str(folder / "live.json"), "TRANSIT_REFRESH_SECONDS": ".1"}
        async with local_server_with_identity(authority, environment=environment) as transit_url:
            url = f"http://127.0.0.1:{free_port()}"
            env = {**os.environ, "FRONTEND_PUBLIC_URL": url, "TRANSIT_API_URL": transit_url, "NEXT_TELEMETRY_DISABLED": "1"}
            with background([node, "node_modules/next/dist/bin/next", "start" if args.production else "dev", "--hostname", "127.0.0.1", "--port", url.rsplit(":",1)[1]], folder / "frontend.log", env=env, cwd=ROOT / "frontend"):
                try:
                    await asyncio.to_thread(wait_for, lambda: httpx.get(url + "/services/transit-analytics", timeout=30, trust_env=False).status_code == 200, "Frontend startup failed", 90)
                    report = await asyncio.to_thread(run_browser, args, url, transit_url, authority, provider, folder)
                except Exception:
                    logs = (folder / "frontend.log").read_text(encoding="utf-8", errors="replace")[-7000:]
                    print(logs.encode("ascii", errors="backslashreplace").decode())
                    raise
    if args.output: Path(args.output).write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser")
    parser.add_argument("--output")
    parser.add_argument("--screenshot")
    parser.add_argument("--production", action="store_true", help="Verify the existing npm run build output using next start")
    asyncio.run(main(parser.parse_args()))
