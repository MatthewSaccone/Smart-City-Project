"""Submitted address lookup for parking only; cached, bounded Photon requests."""

import asyncio
from collections import OrderedDict
from typing import Literal
import hashlib
import json
import math
import os
import time
import unicodedata
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from pydantic import Field

from app.models import ContractModel, SearchItem, SearchResponse, Timestamp, utc_now

ATTRIBUTION = "Location data © OpenStreetMap contributors (ODbL), geocoding by Photon/komoot"
PROVIDER_URL = "https://photon.komoot.io/api/"


class Location(ContractModel):
    location_id: str = Field(pattern=r"^loc_[a-f0-9]{24}$")
    label: str = Field(min_length=1, max_length=400)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    match_type: str
    source: str = "photon_openstreetmap"
    resolved_at: Timestamp


class LocationsResponse(ContractModel):
    items: list[Location]
    requires_selection: bool
    cached: bool
    message: str
    attribution: str = ATTRIBUTION


class SelectedPoint(ContractModel):
    """Caller-selected coordinates, without an invented provider lookup time."""
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    label: Literal["Selected point"] = "Selected point"
    source: Literal["user_selected_coordinates"] = "user_selected_coordinates"
    match_type: Literal["coordinates"] = "coordinates"
    location_id: None = None
    resolved_at: None = None


class NearbyItem(SearchItem):
    distance_m: float = Field(ge=0, allow_inf_nan=False)


class NearbyResponse(SearchResponse):
    items: list[NearbyItem]
    location: Location | SelectedPoint
    radius_m: float
    attribution: str = ATTRIBUTION


def normalized_query(value):
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise HTTPException(422, "The location contains unsupported control characters. Please re-enter it.")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 3 <= len(value) <= 200 or not any(char.isalpha() for char in value):
        raise HTTPException(422, "Enter an address, street and city, landmark or postal code (3–200 characters).")
    return value


class LocationSearch:
    """One active provider call, no queue/retries/autocomplete; never guess a match."""

    def __init__(self, *, client=None, clock=utc_now, monotonic=time.monotonic):
        self.endpoint = os.getenv("PARKING_GEOCODE_URL", PROVIDER_URL)
        parsed = urlparse(self.endpoint)
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"})):
            raise ValueError("PARKING_GEOCODE_URL requires HTTPS or localhost HTTP, without credentials/query/fragment")
        self.timeout = float(os.getenv("PARKING_GEOCODE_TIMEOUT_SECONDS", "1.5"))
        self.ttl = float(os.getenv("PARKING_GEOCODE_CACHE_SECONDS", "3600"))
        if not math.isfinite(self.timeout) or not .1 <= self.timeout <= 1.5:
            raise ValueError("Parking geocoding timeout must be 0.1–1.5 seconds")
        if not math.isfinite(self.ttl) or not 60 <= self.ttl <= 86400:
            raise ValueError("Parking geocoding cache lifetime must be 60–86400 seconds")
        self.client = client or httpx.AsyncClient(timeout=self.timeout, follow_redirects=False, trust_env=False,
            headers={"User-Agent": "SCMS-Parking/1.2 (+https://github.com/MatthewSaccone/Smart-City-Project)"})
        self.clock, self.monotonic = clock, monotonic
        self.queries, self.locations = OrderedDict(), OrderedDict()
        self.lock, self.next_request = asyncio.Lock(), 0.0

    async def close(self):
        await self.client.aclose()

    def _expire(self):
        now = self.monotonic()
        for cache in (self.queries, self.locations):
            for key in [key for key, (deadline, _) in cache.items() if deadline <= now]:
                del cache[key]

    async def search(self, query):
        query = normalized_query(query)
        key = hashlib.sha256(query.casefold().encode()).hexdigest()
        self._expire()
        cached = self.queries.get(key)
        if cached is not None:
            self.queries.move_to_end(key)
            return self._response(cached[1], True)
        wait = self.next_request - self.monotonic()
        if self.lock.locked() or wait > 0:
            raise HTTPException(429, "Location lookup is busy. Wait a moment, then submit your search again.",
                                headers={"Retry-After": str(max(1, math.ceil(wait)))})
        async with self.lock:
            self.next_request = self.monotonic() + 1.1
            try:
                items = await asyncio.wait_for(self._fetch(query), timeout=self.timeout)
            except (asyncio.TimeoutError, httpx.TimeoutException):
                raise HTTPException(504, "Location lookup timed out. Try again or use a previously selected location.") from None
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {429, 503}:
                    # Avoid repeatedly hitting a throttled/unavailable public provider.
                    self.next_request = self.monotonic() + 30
                    raise HTTPException(503, "The location provider is temporarily busy. Try again shortly.",
                                        headers={"Retry-After": "30"}) from None
                raise HTTPException(502, "The location provider could not complete the search. Try a more specific address.") from None
            except (httpx.HTTPError, ValueError, TypeError, KeyError):
                raise HTTPException(502, "Location lookup is unavailable. Try again or use a previously selected location.") from None
        deadline = self.monotonic() + (self.ttl if items else 60)
        self.queries[key] = (deadline, items)
        while len(self.queries) > 128:
            self.queries.popitem(last=False)
        for item in items:
            self.locations[item.location_id] = (deadline, item)
            self.locations.move_to_end(item.location_id)
        while len(self.locations) > 640:
            self.locations.popitem(last=False)
        return self._response(items, False)

    @staticmethod
    def _response(items, cached):
        message = ("Choose the matching location before searching for parking." if items else
                   "No matching location was found. Include a street and city, or try a nearby landmark.")
        return LocationsResponse(items=items, requires_selection=bool(items), cached=cached, message=message)

    def selected(self, location_id):
        self._expire()
        value = self.locations.get(location_id)
        if value is None:
            raise HTTPException(404, "That location selection expired or is unknown. Search for the address again.")
        return value[1]

    async def _fetch(self, query):
        async with self.client.stream("GET", self.endpoint, params={"q": query, "limit": 5, "lang": "en"}) as response:
            response.raise_for_status()
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > 262144:
                    raise ValueError("Geocoding response exceeds byte limit")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
            raise ValueError("Invalid geocoding response")
        items, seen = [], set()
        now = self.clock()
        for feature in data["features"][:5]:
            if not isinstance(feature, dict):
                raise ValueError("Expected a geocoding feature")
            properties, geometry = feature["properties"], feature["geometry"]
            if not isinstance(properties, dict) or not isinstance(geometry, dict):
                raise ValueError("Invalid geocoding feature")
            coordinates = geometry["coordinates"]
            if (geometry["type"] != "Point" or not isinstance(coordinates, list) or len(coordinates) != 2
                    or any(isinstance(item, bool) for item in coordinates)):
                raise ValueError("Expected point coordinates")
            street = " ".join(str(properties.get(key, "")) for key in ("housenumber", "street")).strip()
            parts = []
            for value in (properties.get("name"), street, properties.get("city"), properties.get("state"), properties.get("postcode"), properties.get("country")):
                if value and str(value).casefold() not in {part.casefold() for part in parts}:
                    parts.append(str(value))
            label = ", ".join(parts)
            identity = repr((self.endpoint, properties.get("osm_type"), properties.get("osm_id"), coordinates, label))
            location = Location(location_id="loc_" + hashlib.sha256(identity.encode()).hexdigest()[:24],
                label=label, longitude=coordinates[0], latitude=coordinates[1], resolved_at=now,
                match_type="address" if properties.get("housenumber") else "street" if properties.get("street") else "place")
            if location.location_id not in seen:
                items.append(location)
                seen.add(location.location_id)
        return items
