"""Expose TomTom future departure estimates independently of the historical statistical model."""

from datetime import datetime
from fastapi import APIRouter, Query
from shared.city_data import route_estimate
router=APIRouter()
@router.get('/v1/traffic/provider-forecast')
def provider_forecast(depart_at:datetime,start_latitude:float=Query(ge=-90,le=90),start_longitude:float=Query(ge=-180,le=180),end_latitude:float=Query(ge=-90,le=90),end_longitude:float=Query(ge=-180,le=180)):
    return route_estimate(start_latitude,start_longitude,end_latitude,end_longitude,depart_at)
