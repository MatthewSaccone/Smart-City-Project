"""Shared Photon lookup engine for S4 and S6.

Service adapters supply their existing Pydantic models, environment prefix and
user-facing messages. Each instance owns its cache and rate limiter; this is
not a distributed cache or a global provider quota controller.
"""

import asyncio
from collections import OrderedDict
import hashlib
import json
import math
import os
import time
import unicodedata
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

ATTRIBUTION = "Location data © OpenStreetMap contributors (ODbL), geocoding by Photon/komoot"
PROVIDER_URL = "https://photon.komoot.io/api/"


def normalized_query(value):
    """Normalize submitted text and reject control characters or invalid lengths."""
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise HTTPException(422, "The location contains unsupported control characters. Please re-enter it.")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 3 <= len(value) <= 200 or not any(char.isalpha() for char in value):
        raise HTTPException(422, "Enter an address, street and city, landmark or postal code (3–200 characters).")
    return value


class PhotonLocationSearch:
    """One active provider call, no queue/retries/autocomplete; never guess a match."""

    def __init__(self, *, client=None, clock, monotonic=time.monotonic):
        """Create an isolated cache and bounded provider client for this service."""
        self.endpoint = os.getenv(f"{self.env_prefix}_GEOCODE_URL", PROVIDER_URL)
        parsed = urlparse(self.endpoint)
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"})):
            raise ValueError(f"{self.env_prefix}_GEOCODE_URL requires HTTPS or localhost HTTP, without credentials/query/fragment")
        self.timeout = float(os.getenv(f"{self.env_prefix}_GEOCODE_TIMEOUT_SECONDS", "1.5"))
        self.ttl = float(os.getenv(f"{self.env_prefix}_GEOCODE_CACHE_SECONDS", "3600"))
        if not math.isfinite(self.timeout) or not .1 <= self.timeout <= 1.5:
            raise ValueError(f"{self.service_name} geocoding timeout must be 0.1–1.5 seconds")
        if not math.isfinite(self.ttl) or not 60 <= self.ttl <= 86400:
            raise ValueError(f"{self.service_name} geocoding cache lifetime must be 60–86400 seconds")
        self.client = client or httpx.AsyncClient(timeout=self.timeout, follow_redirects=False, trust_env=False,
            headers={"User-Agent": self.user_agent})
        self.clock, self.monotonic = clock, monotonic
        self.queries, self.locations = OrderedDict(), OrderedDict()
        self.lock, self.next_request = asyncio.Lock(), 0.0

    async def close(self):
        await self.client.aclose()

    # Expiry applies to both query candidates and selection IDs so stale selections cannot outlive the cache.
    def _expire(self):
        now = self.monotonic()
        for cache in (self.queries, self.locations):
            for key in [key for key, (deadline, _) in cache.items() if deadline <= now]:
                del cache[key]

    async def search(self, query):
        """Return cached candidates or perform one rate-limited provider request."""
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

    def _response(self, items, cached):
        message = (self.selection_message if items else
                   "No matching location was found. Include a street and city, or try a nearby landmark.")
        return self.response_model(items=items, requires_selection=bool(items), cached=cached, message=message)

    def selected(self, location_id):
        """Resolve a temporary selection ID from this instance’s cache."""
        self._expire()
        value = self.locations.get(location_id)
        if value is None:
            raise HTTPException(404, "That location selection expired or is unknown. Search for the address again.")
        return value[1]

    async def _fetch(self, query):
        """Bound the response size and normalize at most five provider features."""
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
            location = self.location_model(location_id="loc_" + hashlib.sha256(identity.encode()).hexdigest()[:24],
                label=label, longitude=coordinates[0], latitude=coordinates[1], resolved_at=now,
                match_type="address" if properties.get("housenumber") else "street" if properties.get("street") else "place")
            if location.location_id not in seen:
                items.append(location)
                seen.add(location.location_id)
        return items
