"""OilAPI free-tier delayed prices. No retries, no automatic upgrades."""
import json
import math
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from fastapi import HTTPException

BASE = "https://api.oilapi.net/v1/"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def configured():
    return bool(os.getenv("OIL_API_KEY", "").strip())


def reserve(now=None):
    # Shared by local Compose replicas using the existing gasoline-data volume.
    # Fail closed if the persistent counter is unavailable.
    now = now or datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    minute = now.strftime("%Y-%m-%dT%H:%M")
    try:
        daily = min(45, max(0, int(os.getenv("OIL_API_DAILY_LIMIT", "45"))))
        path = Path(os.getenv("S7_DATABASE_PATH", "data/gasoline.sqlite")).parent / "oilapi-quota.sqlite"
        with sqlite3.connect(path, timeout=1) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS quota (bucket TEXT PRIMARY KEY, used INTEGER NOT NULL)")
            conn.execute("DELETE FROM quota WHERE bucket < ?", (day,))
            for bucket, cap in ((day, daily), (minute, 8)):
                row = conn.execute("SELECT used FROM quota WHERE bucket=?", (bucket,)).fetchone()
                if (row[0] if row else 0) >= cap:
                    raise HTTPException(429, "OilAPI application limit reached. Try again after the quota resets (UTC).")
            for bucket in (day, minute):
                conn.execute("INSERT INTO quota VALUES (?,1) ON CONFLICT(bucket) DO UPDATE SET used=used+1", (bucket,))
    except (sqlite3.Error, ValueError, OSError):
        raise HTTPException(503, "OilAPI usage counter unavailable; no external request was made.") from None


def fetch(endpoint, params):
    key = os.getenv("OIL_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "OilAPI is not configured. Use the nearby fuel station search instead.")
    if endpoint not in ("prices/retail", "stations"):
        raise ValueError("Unsupported OilAPI endpoint")
    reserve()
    req = Request(BASE + endpoint + "?" + urlencode(params), headers={"X-API-Key": key, "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=3) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Large response")
            result = json.loads(raw)
            if not isinstance(result, dict) or "data" not in result:
                raise ValueError("Invalid response")
            return result["data"]
    except HTTPError as exc:
        if exc.code == 429:
            raise HTTPException(429, "OilAPI free quota or rate limit reached. Use nearby station search or try later.") from None
        if exc.code in (401, 403):
            raise HTTPException(503, "OilAPI credentials or free-plan access unavailable. No upgrade was attempted.") from None
        if exc.code == 404:
            return None
        raise HTTPException(502, "OilAPI could not complete this search.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise HTTPException(502, "OilAPI is temporarily unavailable.") from None


def price_row(row, station=False):
    if not isinstance(row, dict):
        return None
    value = row.get("price")
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return None
    currency, unit = row.get("currency"), row.get("unit")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency) or not isinstance(unit, str) or not unit:
        return None
    return {"fuel": row.get("fuel"), "price": value, "currency": currency, "unit": unit,
            "date": row.get("date"), "kind": row.get("kind"), "interval": row.get("interval"),
            "freshness": row.get("freshness"), "changed_at": row.get("changed_at"),
            "checked_at": row.get("checked_at"), "stale": row.get("stale") is True}


def result(items, **extra):
    return {"source": "OilAPI", "data_status": "delayed_provider_prices" if items else "no_data",
            "is_live": False, "as_of": datetime.now(timezone.utc).isoformat(), "items": items, **extra}


def country_prices(country):
    if not isinstance(country, str) or not re.fullmatch("[A-Za-z]{2}", country):
        raise HTTPException(422, "Choose a valid two-letter country code.")
    country = country.upper()
    data = fetch("prices/retail", {"country": country.lower()})
    if data is None:
        return result([], country=country)
    if not isinstance(data, dict) or data.get("country") != country or not isinstance(data.get("fuels"), list):
        raise HTTPException(502, "OilAPI returned an unexpected country response.")
    return result([p for row in data["fuels"] if (p := price_row(row)) is not None], country=country)


def station_prices(latitude, longitude, radius_m):
    data = fetch("stations", {"near": f"{latitude},{longitude}", "radius_km": radius_m / 1000,
                              "sort": "distance", "per_page": 20})
    if data is None:
        return result([])
    if not isinstance(data, list):
        raise HTTPException(502, "OilAPI returned an unexpected station response.")
    items = []
    for row in data[:20]:
        if not isinstance(row, dict) or not isinstance(row.get("prices"), list):
            continue
        prices = [p for q in row["prices"] if (p := price_row(q, True)) is not None]
        if not prices:
            continue
        d = row.get("distance_km")
        items.append({"name": row.get("name") or row.get("brand") or "Unnamed fuel station",
                      "address": row.get("address"), "country": row.get("country"),
                      "distance_m": d * 1000 if type(d) in (float,int) and math.isfinite(d) and d >= 0 else None,
                      "prices": prices})
    return result(items)
