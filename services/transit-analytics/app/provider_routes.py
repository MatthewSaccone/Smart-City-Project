"""Expose nearby published stops and departures through the configured transit source."""

from fastapi import APIRouter, Path, Query
from shared.published_transit import nearby_stops, arrivals
from shared import transitland_provider
router=APIRouter()
@router.get('/v1/transit/published/stops')
def stops(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    if transitland_provider.configured():
        return transitland_provider.nearby_stops(latitude,longitude,radius_m)
    return nearby_stops(latitude,longitude,radius_m)
@router.get('/v1/transit/published/stops/{stop_id}/arrivals')
def stop_arrivals(stop_id:str=Path(min_length=1,max_length=128),window_minutes:int=Query(60,ge=1,le=180)):
    if transitland_provider.configured():
        return transitland_provider.arrivals(stop_id,window_minutes=window_minutes)
    return arrivals(stop_id,window_minutes=window_minutes)
