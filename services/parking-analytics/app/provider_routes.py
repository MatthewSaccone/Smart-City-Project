from fastapi import APIRouter, Query
from shared.city_data import mapped_parking
router=APIRouter()
@router.get('/v1/parking/mapped-facilities')
def parking_locations(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return mapped_parking(latitude,longitude,radius_m)
