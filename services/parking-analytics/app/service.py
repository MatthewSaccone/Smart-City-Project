"""Independent catalog/pricing and aggregate occupancy, with honest outage fallback."""

import logging
import os
import threading

from fastapi import HTTPException

from app.analytics import congestion_for_ratio, distance_m
from app.cache import AggregateCache, CachedSnapshot
from app.catalog import load_demo, load_prices
from app.models import (FacilityDetailResponse, OccupancySnapshot, Pagination, PricingDetails,
                        PricingOverview, SearchItem, SearchResponse, utc_now)
from app.sources import FileSource, FixtureSource, UnavailableSource


logger = logging.getLogger("parking")
OCCUPANCY_FRESH_SECONDS = 300
PRICE_FRESH_SECONDS = 86400


def stale(timestamp, now, threshold):
    # Unknown/future timestamps cannot establish freshness.
    return timestamp is None or not 0 <= (now - timestamp).total_seconds() <= threshold


class ParkingService:
    def __init__(self, *, source=None, cache_path=None, clock=utc_now):
        self.clock = clock
        self.lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._pending_snapshot = None
        self.facilities = []
        self.prices = {}
        self.source = source
        self.catalog_available = False
        self.feed_available = False
        self.snapshot = None
        self._indexed_snapshot = None
        self._occupancy_by_id = {}
        self.cache = None
        self.catalog_source = "simulated_fixture"
        self.pricing_available = True
        self.database_mode = bool(os.getenv("PARKING_DATABASE_URL"))
        self.occupancy_retention = None
        try:
            if self.database_mode:
                self.source = self.source or UnavailableSource()
            else:
                self.facilities, observations, as_of = load_demo()
                self.catalog_available = True
            if self.source is None and not self.database_mode:
                mode = os.getenv("PARKING_OCCUPANCY_MODE", "fixture")
                if mode == "fixture":
                    self.source = FixtureSource(observations, as_of)
                elif mode == "unavailable":
                    self.source = UnavailableSource()
                elif mode == "file":
                    self.source = FileSource(os.environ["PARKING_OCCUPANCY_FILE"])
                else:
                    raise ValueError("Invalid PARKING_OCCUPANCY_MODE")
        except Exception as exc:
            logger.warning("Catalog/source setup failed: %s", type(exc).__name__)
            self.source = UnavailableSource()
        try:
            if not self.database_mode:
                self.prices = load_prices(self.clock())
        except Exception as exc:
            logger.warning("Tariff load unavailable: %s", type(exc).__name__)
        try:
            self.cache = AggregateCache(cache_path)
            self.snapshot = self.cache.read() if not self.database_mode else None
            if self.snapshot is not None:
                self._validate_feed(self.snapshot)
        except Exception as exc:
            logger.warning("Aggregate cache unavailable: %s", type(exc).__name__)
            self.snapshot = None
            if self.cache is None:
                self.cache = AggregateCache()

    def require_catalog(self):
        if not self.catalog_available:
            raise HTTPException(503, "Parking facility catalog unavailable")

    def _validate_feed(self, feed):
        facilities = {item.facility_id: item for item in self.facilities}
        if len({item.facility_id for item in feed.items}) != len(feed.items):
            raise ValueError("Duplicate aggregate facility IDs")
        for item in feed.items:
            facility = facilities.get(item.facility_id)
            if facility is None:
                raise ValueError("Unknown aggregate facility")
            occupied, available = item.estimated_occupied_spaces, item.estimated_available_spaces
            if occupied is None:
                if available is not None or item.occupancy_ratio is not None or item.congestion != "unknown":
                    raise ValueError("Inconsistent unknown aggregate")
            elif (occupied > facility.capacity or available != facility.capacity - occupied
                  or item.occupancy_ratio is None
                  or abs(item.occupancy_ratio - occupied / facility.capacity) > 0.0001
                  or item.congestion != congestion_for_ratio(item.occupancy_ratio)):
                raise ValueError("Aggregate does not match catalog capacity")
            if item.latest_observation_at and item.latest_observation_at > self.clock():
                raise ValueError("Future occupancy measurement")

    def refresh(self):
        with self._refresh_lock:
            self._refresh()

    def _refresh(self):
        if not self.catalog_available:
            return
        try:
            feed = self.source.load(self.facilities)
            snapshot_to_persist = None
            with self.lock:
                self._validate_feed(feed)
                if self.snapshot is None or feed.model_dump() != self.snapshot.model_dump(exclude={"service_updated_at"}):
                    snapshot = CachedSnapshot(**feed.model_dump(), service_updated_at=self.clock())
                    self.snapshot = snapshot
                    self._pending_snapshot = snapshot
                snapshot_to_persist = self._pending_snapshot
                self.feed_available = True
            if snapshot_to_persist is not None:
                try:
                    self.cache.write(snapshot_to_persist)
                except Exception as exc:
                    logger.warning("Aggregate persistence unavailable: %s", type(exc).__name__)
                else:
                    self._pending_snapshot = None
        except Exception as exc:
            with self.lock:
                self.feed_available = False
            logger.warning("Occupancy refresh unavailable: %s", type(exc).__name__)

    def detail(self, facility, now):
        with self.lock:
            cached = self.snapshot
            if cached is not self._indexed_snapshot:
                self._occupancy_by_id = {item.facility_id: item for item in cached.items} if cached else {}
                self._indexed_snapshot = cached
            item = self._occupancy_by_id.get(facility.facility_id)
            if cached and self.occupancy_retention is not None and not (
                    0 <= (now - cached.service_updated_at).total_seconds() <= self.occupancy_retention):
                item = None
            if item is None:
                occupancy = OccupancySnapshot()
            elif item.estimated_occupied_spaces is None:
                occupancy = OccupancySnapshot(observed_at=item.latest_observation_at,
                    service_updated_at=cached.service_updated_at, source=cached.source)
            else:
                is_stale = stale(item.latest_observation_at, now, OCCUPANCY_FRESH_SECONDS)
                kind = "simulated" if cached.simulated else "live" if self.feed_available and not is_stale else "cached"
                occupancy = OccupancySnapshot(
                    estimated_occupied_spaces=item.estimated_occupied_spaces,
                    estimated_available_spaces=item.estimated_available_spaces,
                    occupancy_ratio=item.occupancy_ratio, congestion=item.congestion,
                    observed_at=item.latest_observation_at, service_updated_at=cached.service_updated_at,
                    source=cached.source, data_status=kind, is_live=kind == "live", is_stale=is_stale,
                )
            price = self.prices.get(facility.facility_id, PricingDetails())
            price = price.model_copy(update={"is_stale": stale(price.source_updated_at, now, PRICE_FRESH_SECONDS)})
            if not self.pricing_available and price.data_status == "live":
                price = price.model_copy(update={"is_live": False, "data_status": "cached"})
        availability = "unknown"
        if facility.facility_status == "closed":
            availability = "closed"
        elif (facility.facility_status == "open" and occupancy.data_status == "live" and not occupancy.is_stale
              and occupancy.estimated_available_spaces is not None):
            availability = "available" if occupancy.estimated_available_spaces > 0 else "full"
        return FacilityDetailResponse(facility=facility, availability_status=availability,
                                      occupancy=occupancy, pricing=price, as_of=now,
                                      facility_source=self.catalog_source)

    def search(self, *, bounds=None, center=None, radius_m=None, facility_status=None,
               availability_status=None, sort_by="name", sort_order="asc", limit=25, offset=0):
        """One filtering/pagination path for the original box and address-based radius search."""
        self.require_catalog()
        now = self.clock()
        results = []
        with self.lock:
            for facility in self.facilities:
                if bounds is not None:
                    south, west, north, east = bounds
                    if not south <= facility.latitude <= north or not west <= facility.longitude <= east:
                        continue
                if facility_status is not None and facility.facility_status != facility_status:
                    continue
                distance = distance_m(*center, facility.latitude, facility.longitude) if center else None
                if distance is not None and distance > radius_m:
                    continue
                detail = self.detail(facility, now)
                if availability_status is not None and detail.availability_status != availability_status:
                    continue
                price = detail.pricing
                starting_rate = price.rates[0] if price.rates else None
                overview = PricingOverview(**price.model_dump(exclude={"rates", "additional_fees", "tax_included"}),
                    starting_rate_amount=starting_rate.amount if starting_rate else None,
                    starting_rate_unit=starting_rate.unit if starting_rate else None)
                item = SearchItem(**facility.model_dump(), availability_status=detail.availability_status,
                                  occupancy=detail.occupancy, pricing=overview)
                results.append((distance, item))
            results.sort(key=lambda pair: pair[1].facility_id)
            results.sort(key=lambda pair: pair[0] if sort_by == "distance_m" else getattr(pair[1], sort_by),
                         reverse=sort_order == "desc")
            selected = results[offset:offset + limit]
            response = SearchResponse(items=[item for _, item in selected], as_of=now, facility_source=self.catalog_source,
                pagination=Pagination(limit=limit, offset=offset, total=len(results), has_more=offset + limit < len(results)))
        return response, [distance for distance, _ in selected]
