"""Expose mapped facilities, provider nearby search and regional occupancy observations."""

from fastapi import APIRouter, Query
from shared.city_data import mapped_parking
from shared.global_city_provider import nearby_places
from shared.regional_observations import parking_occupancy
router=APIRouter()
@router.get('/v1/parking/mapped-facilities')
def parking_locations(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return mapped_parking(latitude,longitude,radius_m)

@router.get('/v1/parking/provider/nearby')
def provider_parking(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return nearby_places('parking',latitude,longitude,radius_m)

@router.get('/v1/parking/provider/occupancy')
def provider_occupancy(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return parking_occupancy(latitude,longitude,radius_m)
