from fastapi import APIRouter, Query
from shared.city_data import municipal_restrictions
router=APIRouter()
@router.get('/v1/incidents/municipal/restrictions')
def restrictions(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=25000)):
    return municipal_restrictions(latitude,longitude,radius_m)
