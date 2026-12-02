"""Real headless-browser S4 flow; isolated signed identity/provider, no public API load.

Requires the existing frontend npm dependencies and Chrome (or --browser PATH).
Uses the websockets dependency already installed by uvicorn[standard].
"""

import argparse
import asyncio
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from websockets.sync.client import connect

from verify_refinement import ROOT, SERVICE, provider_fixture, geocoding_fixture
from benchmark import local_server_with_identity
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
        self.evaluate('document.getElementById("parking-address").focus(); document.getElementById("parking-address").select()')
        self.call("Input.insertText", text=query)
        self.evaluate('document.getElementById("parking-address").form.requestSubmit()')
        wait_for(lambda: self.idle(), "Address search never finished")

    def key(self, key, code, virtual):
        self.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=code, windowsVirtualKeyCode=virtual)
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, windowsVirtualKeyCode=virtual)


def run_browser(args, url, authority, provider, folder):
    browser = args.browser or shutil.which("google-chrome") or shutil.which("chromium")
    if not browser:
        for candidate in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                          r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
            if Path(candidate).exists():
                browser = candidate
                break
    if not browser:
        raise RuntimeError("Install Chrome/Chromium or supply --browser PATH")
    profile = folder / "browser-profile"
    command = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", "--remote-debugging-port=0", f"--user-data-dir={profile}", "about:blank"]
    report = {"verified_at": datetime.now(timezone.utc).isoformat(), "browser": str(browser),
        "identity": "ephemeral RSA/JWKS cookie; existing session helper and normal JWT checks; OAuth login/refresh not exercised",
        "parking_data": "simulated", "geocoder": "isolated HTTP fixture; no public provider calls", "checks": [],
        "frontend_mode": "production" if args.production else "development"}
    with background(command, folder / "browser.log"):
        port = int(wait_for(lambda: (profile / "DevToolsActivePort").read_text().splitlines()[0], "Browser did not start"))
        with httpx.Client(timeout=60, trust_env=False) as client:
            target = client.get(f"http://127.0.0.1:{port}/json/list").json()[0]
            dev = DevTools(target["webSocketDebuggerUrl"])
            try:
                dev.call("Runtime.enable")
                dev.call("Network.enable")
                dev.call("Page.enable")
                dev.call("Page.navigate", url=url + "/services/parking-analytics")
                wait_for(lambda: dev.evaluate('document.getElementById("parking-address") !== null') and dev.idle(), "Parking page did not load", 90)
                # The server renders the field before its React event handlers hydrate.
                wait_for(lambda: dev.evaluate('Object.keys(document.getElementById("parking-address")).some(k=>k.startsWith("__reactProps") && typeof document.getElementById("parking-address")[k].onChange === "function")'), "Address form did not hydrate")
                dev.search("100 King Street W, Toronto, ON")
                wait_for(lambda: "Sign in with Authentik using the link above" in dev.text(), "Anonymous flow did not ask for sign-in")
                report["checks"].append("anonymous search gives clear sign-in error")
                token = authority.token()
                assert dev.call("Network.setCookie", name="sc_access", value=token, url=url, httpOnly=True, sameSite="Lax")["success"]
                assert "sc_access" not in dev.evaluate("document.cookie")
                assert token not in dev.text()
                dev.search("100 King Street W, Toronto, ON")
                wait_for(lambda: dev.evaluate('document.querySelectorAll("input[type=radio]").length === 2'), "Ambiguous choices missing")
                assert dev.evaluate('document.querySelectorAll("input[type=radio]:checked").length') == 0
                assert dev.evaluate('document.querySelector("input[type=radio]").form.checkValidity()') is False
                dev.evaluate('document.querySelector("input[type=radio]").focus()')
                dev.key(" ", "Space", 32)
                assert dev.evaluate('document.querySelector("input[type=radio]").checked')
                dev.evaluate('document.querySelector("input[type=radio]").form.requestSubmit()')
                wait_for(lambda: dev.idle() and "Nearby parking" in dev.text(), "Nearby results missing")
                assert "CAD" in dev.text() and "Current availability is unknown" in dev.text()
                assert "Simulated demonstration data" in dev.text() and "Observation time:" in dev.text()
                report["checks"].append("typed address, ambiguity, required explicit selection and keyboard radio work")
                report["checks"].append("nearby cards show currency, observation time and honest simulated occupancy")
                dev.evaluate('document.querySelector("button[aria-label]").click()')
                wait_for(lambda: dev.idle() and dev.evaluate('document.getElementById("facility-details") !== null'), "Details missing")
                assert "Price updated by source: Not supplied by the source" in dev.text()
                assert "per hour" in dev.text() and "per day" in dev.text() and "Additional fees" in dev.text()
                assert dev.evaluate('document.activeElement.getAttribute("aria-labelledby")') == "facility-details"
                dev.evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent === "Close details").click()')
                assert dev.evaluate('document.activeElement.getAttribute("aria-label").startsWith("View details")')
                report["checks"].append("facility rates/fees and unknown provider timestamps; details focus and return focus")
                # Current availability filter must not treat simulated full counts as live.
                dev.evaluate('const s = Array.from(document.querySelectorAll("select")).find(s=>s.parentElement.textContent.includes("Current availability")); s.value="full"; s.dispatchEvent(new Event("change",{bubbles:true}))')
                assert dev.evaluate('document.getElementById("parking-results") === null')
                dev.evaluate('document.querySelector("input[type=radio]").form.requestSubmit()')
                wait_for(lambda: dev.idle() and "No parking facilities match" in dev.text(), "Empty results message missing")
                report["checks"].append("filter changes clear previous results and empty results explain coverage")
                dev.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
                assert dev.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile horizontal overflow"
                unlabeled = dev.evaluate('Array.from(document.querySelectorAll("input,select")).filter(e=>!e.labels?.length).length')
                assert unlabeled == 0
                assert dev.evaluate('document.querySelector("[aria-live=polite]") !== null && document.querySelector("h1") !== null')
                report["checks"].append("390px viewport, associated input labels and live status region")
                if args.screenshot:
                    screenshot = dev.call("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"]
                    Path(args.screenshot).write_bytes(base64.b64decode(screenshot))
                provider["available"] = False
                dev.search("Different address, Toronto, ON")
                if "Location lookup is busy" in dev.text():
                    # Respect the real adapter's 1.1-second throttle, even with a local fixture.
                    time.sleep(1.2)
                    dev.search("Different address, Toronto, ON")
                wait_for(lambda: "temporarily busy" in dev.text(), "Provider outage error missing")
                assert dev.evaluate('document.querySelector("[role=alert]") !== null')
                dev.search("100 King Street W, Toronto, ON")
                assert "cached location matches" in dev.text()
                assert dev.evaluate('document.querySelectorAll("input[type=radio]:checked").length') == 0
                report["checks"].append("provider outage is actionable; cached destination remains usable without guessing")
                # Exercise the real route handler independently of browser validation.
                endpoint = url + "/api/parking"
                for payload, expected in (({"action": "other"}, 400), ({"action": "details", "facility_id": "../secret"}, 422),
                    ({"action": "details", "facility_id": "does-not-exist"}, 404),
                    ({"action": "locations", "query": "Toronto", "url": "https://example.com"}, 422),
                    ({"action": "nearby", "location_id": "loc_" + "a"*24, "radius_m": 5001}, 422),
                    ({"action": "nearby", "latitude": True, "longitude": 0}, 422),
                    ({"action": "nearby", "latitude": 0}, 422),
                    ({"action": "nearby", "latitude": 0, "longitude": 0, "location_id": "loc_" + "a"*24}, 422)):
                    result = client.post(endpoint, json=payload, headers={"Origin": url, "Cookie": "sc_access=" + token})
                    assert result.status_code == expected, (result.status_code, expected)
                    assert result.headers["Cache-Control"] == "no-store"
                assert client.post(endpoint, content="x"*4097, headers={"Origin": url, "Cookie": "sc_access="+token}).status_code == 413
                assert client.post(endpoint, content="{broken", headers={"Origin": url, "Cookie": "sc_access="+token}).status_code == 400
                assert client.post(endpoint, json={"action": "locations", "query": "Toronto"}, headers={"Origin": "https://wrong.example", "Cookie": "sc_access="+token}).status_code == 403
                denied = authority.token(roles=["service"], permissions=[])
                assert client.post(endpoint, json={"action": "details", "facility_id": "demo-central"}, headers={"Origin": url, "Cookie": "sc_access="+denied}).status_code == 403
                expired = authority.token(exp=int((datetime.now(timezone.utc)-timedelta(minutes=1)).timestamp()))
                assert client.post(endpoint, json={"action": "details", "facility_id": "demo-central"}, headers={"Origin": url, "Cookie": "sc_access="+expired}).status_code == 401
                report["checks"].append("real API handler enforces origin, allowlist, IDs, radius, no-store, roles and expired JWT")
                calls = provider["requests"]
                point = {"label": "Controlled Toronto map point", "latitude": 43.6485, "longitude": -79.3818}
                dev.evaluate("sessionStorage.setItem('city-place', " + json.dumps(json.dumps(point)) + "); true")
                dev.call("Page.navigate", url=url + "/services/parking-analytics")
                wait_for(lambda: "Use map location for parking" in dev.text(), "Selected map location was not offered")
                dev.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent==='Use map location for parking').click()")
                wait_for(lambda: dev.evaluate("document.querySelector('input[value=\"map-selection\"]')?.checked"), "Map point was not explicitly selected")
                dev.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent==='Find parking').click()")
                wait_for(lambda: "Nearby parking" in dev.text() and dev.idle(), "Map-based parking search failed")
                assert "Controlled Toronto map point" in dev.text() and provider["requests"] == calls
                report["checks"].append("existing map selection reuses coordinates without another geocoder lookup or replica-local ID")
                assert not dev.exceptions, dev.exceptions
                report["uncaught_browser_exceptions"] = dev.exceptions
                report["provider_requests"] = provider["requests"]
                report["passed"] = True
            except Exception:
                (SERVICE / ".refinement-browser.log").write_text(dev.text()[-6000:], encoding="utf-8")
                raise
            finally:
                dev.connection.__exit__(None, None, None)
    return report


async def main(args):
    node = shutil.which("node")
    if not node or not (ROOT / "frontend/node_modules/next/dist/bin/next").exists():
        raise RuntimeError("Run npm ci in frontend first")
    with EphemeralIdentity() as authority, provider_fixture() as (provider_url, provider), tempfile.TemporaryDirectory(prefix="s4-dashboard-") as directory:
        folder = Path(directory)
        second = geocoding_fixture()["features"][0]
        second["properties"].update(osm_id=2, city="London")
        second["geometry"]["coordinates"] = [-81.24, 42.99]
        provider["payload"]["features"].append(second)
        async with local_server_with_identity(authority, environment={"PARKING_GEOCODE_URL": provider_url}) as (parking_url, _):
            url = f"http://127.0.0.1:{free_port()}"
            env = {**os.environ, "PARKING_API_URL": parking_url, "FRONTEND_PUBLIC_URL": url, "NEXT_TELEMETRY_DISABLED": "1"}
            with background([node, "node_modules/next/dist/bin/next", "start" if args.production else "dev", "--hostname", "127.0.0.1", "--port", url.rsplit(":", 1)[1]], folder / "frontend.log", env=env, cwd=ROOT / "frontend"):
                try:
                    def started():
                        return httpx.get(url + "/services/parking-analytics", timeout=30, trust_env=False).status_code == 200
                    await asyncio.to_thread(wait_for, started, "Frontend did not start", 90)
                    report = await asyncio.to_thread(run_browser, args, url, authority, provider, folder)
                except Exception:
                    # Logs contain no bearer tokens; request bodies are never printed.
                    logs = (folder / "frontend.log").read_text(encoding="utf-8", errors="replace")[-6000:]
                    print(logs.encode("ascii", errors="backslashreplace").decode())
                    raise
    encoded = json.dumps(report, indent=2)
    if args.output:
        Path(args.output).write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser")
    parser.add_argument("--output")
    parser.add_argument("--screenshot", help="Optional local screenshot path")
    parser.add_argument("--production", action="store_true", help="Verify the existing npm run build output using next start")
    asyncio.run(main(parser.parse_args()))
