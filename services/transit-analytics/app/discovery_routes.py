"""S6-owned compatible discovery additions; original T008 operations remain."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from starlette.concurrency import run_in_threadpool

from app.discovery import NearbyStopsResponse, RouteNamesQuery, RouteStopsQuery, StopMatch, StopNamesQuery
from app.locations import ATTRIBUTION, LocationsResponse, SelectedPoint
from app.models import ErrorEnvelope, Identifier, Mode, Route, ScheduleResponse
from app.routes import StopsQuery

router = APIRouter(prefix="/v1/transit", tags=["Transit discovery"],
    responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 422, 429, 500, 502, 503, 504)})


@router.get("/stops/search", response_model=ScheduleResponse[StopMatch], operation_id="findTransitStopsByName")
def stop_names(request: Request, query: Annotated[StopNamesQuery, Query()]):
    return request.app.state.transit.directory("stops", query)


@router.get("/routes/search", response_model=ScheduleResponse[Route], operation_id="findTransitRoutesByName")
def route_names(request: Request, query: Annotated[RouteNamesQuery, Query()]):
    return request.app.state.transit.directory("routes", query)


@router.get("/routes/{route_id:path}/stops", response_model=ScheduleResponse[StopMatch], operation_id="getTransitRouteStops")
def route_stops(request: Request, route_id: Annotated[Identifier, Path()], query: Annotated[RouteStopsQuery, Query()]):
    return request.app.state.transit.route_stops(route_id, query)


@router.get("/locations", response_model=LocationsResponse, operation_id="findTransitLocations")
async def locations(request: Request, query: str = Query(min_length=3, max_length=200)):
    if set(request.query_params) != {"query"}:
        raise HTTPException(422, "Unsupported location query parameter")
    return await request.app.state.locations.search(query)


@router.get("/nearby", response_model=NearbyStopsResponse, operation_id="findTransitStopsNearLocation")
async def nearby(request: Request, location_id: str | None = Query(default=None, pattern=r"^loc_[a-f0-9]{24}$"),
    latitude: float | None = Query(default=None, ge=-90, le=90, allow_inf_nan=False),
    longitude: float | None = Query(default=None, ge=-180, le=180, allow_inf_nan=False),
    radius_m: float = Query(default=1000, gt=0, le=20000, allow_inf_nan=False), mode: Mode | None = None,
    sort_by: Literal["distance_m", "name"] = "distance_m", sort_order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    if set(request.query_params) - {"location_id", "latitude", "longitude", "radius_m", "mode", "sort_by", "sort_order", "limit", "offset"}:
        raise HTTPException(422, "Unsupported nearby query parameter")
    if location_id is not None:
        if latitude is not None or longitude is not None:
            raise HTTPException(422, "Choose a cached location ID or a latitude/longitude pair, not both")
        selected = request.app.state.locations.selected(location_id)
    else:
        if latitude is None or longitude is None:
            raise HTTPException(422, "Choose a location ID or supply both selected coordinates")
        selected = SelectedPoint(latitude=latitude, longitude=longitude)
    query = StopsQuery(latitude=selected.latitude, longitude=selected.longitude, radius_m=radius_m,
        mode=mode, sort_by=sort_by, sort_order=sort_order, limit=limit, offset=offset)
    result = await run_in_threadpool(request.app.state.transit.search, "stops", query, include_routes=True)
    return NearbyStopsResponse(**result.model_dump(), location=selected, radius_m=radius_m,
        attribution=ATTRIBUTION if location_id is not None else "Search centre supplied by the caller; no address lookup performed for this request.")
