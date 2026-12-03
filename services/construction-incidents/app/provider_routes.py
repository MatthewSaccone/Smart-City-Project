"""Expose separately attributed municipal restrictions and TomTom current incident observations."""

from fastapi import APIRouter, Query
from shared.city_data import municipal_restrictions
from shared.global_city_provider import incidents
router=APIRouter()
@router.get('/v1/incidents/municipal/restrictions')
def restrictions(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=25000)):
    return municipal_restrictions(latitude,longitude,radius_m)

@router.get('/v1/incidents/provider/current')
def provider_incidents(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return incidents(latitude,longitude,radius_m)
