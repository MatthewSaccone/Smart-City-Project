"""Additive, S4-owned address UX operations. Existing T008 paths are unchanged."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_principal
from app.locations import ATTRIBUTION, LocationsResponse, NearbyItem, NearbyResponse, SelectedPoint
from app.models import AvailabilityStatus, FacilityStatus
from app.routes import ERROR_RESPONSES, validate_query

router = APIRouter(prefix="/v1/parking", tags=["Parking locations"], responses=ERROR_RESPONSES,
                   dependencies=[Depends(get_current_principal)])


@router.get("/locations", response_model=LocationsResponse, operation_id="findParkingLocations")
async def find_locations(request: Request, query: str = Query(min_length=3, max_length=200)):
    """Submit an address/street and city/landmark/postal code; explicitly choose a candidate."""
    validate_query(request, {"query"})
    return await request.app.state.locations.search(query)


@router.get("/nearby", response_model=NearbyResponse, operation_id="searchNearbyParking")
async def nearby(request: Request, location_id: str | None = Query(default=None, pattern=r"^loc_[a-f0-9]{24}$"),
    latitude: float | None = Query(default=None, ge=-90, le=90, allow_inf_nan=False),
    longitude: float | None = Query(default=None, ge=-180, le=180, allow_inf_nan=False),
    radius_m: float = Query(default=1000, ge=50, le=5000, allow_inf_nan=False),
    facility_status: FacilityStatus | None = None, availability_status: AvailabilityStatus | None = None,
    sort_by: Literal["distance_m", "name", "facility_id"] = "distance_m",
    sort_order: Literal["asc", "desc"] = "asc", limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0)):
    validate_query(request, {"location_id", "latitude", "longitude", "radius_m", "facility_status", "availability_status", "sort_by", "sort_order", "limit", "offset"})
    if location_id is not None:
        if latitude is not None or longitude is not None:
            raise HTTPException(422, "Choose a cached location ID or a latitude/longitude pair, not both")
        location = request.app.state.locations.selected(location_id)
    else:
        if latitude is None or longitude is None:
            raise HTTPException(422, "Choose a location ID or supply both selected coordinates")
        location = SelectedPoint(latitude=latitude, longitude=longitude)
    # Keep location-cache access on its event loop and the synchronous catalog
    # search in FastAPI's worker pool, as with the original coordinate endpoint.
    result, distances = await run_in_threadpool(request.app.state.parking.search,
        center=(location.latitude, location.longitude), radius_m=radius_m,
        facility_status=facility_status, availability_status=availability_status, sort_by=sort_by,
        sort_order=sort_order, limit=limit, offset=offset)
    return NearbyResponse(**result.model_dump(exclude={"items"}), location=location, radius_m=radius_m,
        attribution=ATTRIBUTION if location_id is not None else "Search centre supplied by the caller; no address lookup performed for this request.",
        items=[NearbyItem(**item.model_dump(), distance_m=round(distance, 3)) for item, distance in zip(result.items, distances)])
