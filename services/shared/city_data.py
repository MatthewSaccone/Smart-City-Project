"""Optional, independently sourced city data. No synthetic fallback on these paths."""
import json
import math
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from fastapi import HTTPException

TOMTOM = 'https://api.tomtom.com/routing/1/calculateRoute/'
TORONTO_ROADS = 'https://gis.toronto.ca/arcgis/rest/services/cot_geospatial2/FeatureServer/5/query'
TORONTO_BOUNDS = (43.55, -79.65, 43.86, -79.10)
OSM_SOURCE = 'OpenStreetMap contributors (ODbL)'


def utcnow():
    return datetime.now(timezone.utc)


def distance_m(lat, lon, a, b):
    x, y = math.radians(lat), math.radians(a)
    h = math.sin((y-x)/2)**2 + math.cos(x)*math.cos(y)*math.sin(math.radians(b-lon)/2)**2
    return 2*6371008.8*math.asin(min(1, math.sqrt(h)))


def inside(lat, lon, bbox):
    return bbox[0] <= lat <= bbox[2] and bbox[1] <= lon <= bbox[3]


def get_json(url, params, timeout=3.5):
    # Fixed provider URLs only; never pass a bearer token to an outside provider.
    try:
        request = Request(url + '?' + urlencode(params), headers={'Accept':'application/json','User-Agent':'SmartCityCourseProject/1.0'})
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(4*1024*1024+1)
        if len(raw) > 4*1024*1024:
            raise ValueError('Oversized provider response')
        result = json.loads(raw)
        if not isinstance(result, dict): raise ValueError('Invalid provider response')
        return result
    except (OSError, ValueError, TypeError) as exc:
        # Avoid logging the URL, which may contain a provider key.
        raise HTTPException(503, 'The external data provider is temporarily unavailable. Try again shortly.') from None


def route_estimate(start_latitude, start_longitude, end_latitude, end_longitude, depart_at=None):
    key = os.getenv('TOMTOM_API_KEY', '').strip()
    if not key:
        raise HTTPException(503, 'Traffic estimates require a configured traffic data provider. Ask the administrator to configure TomTom.')
    if not 1 <= distance_m(start_latitude,start_longitude,end_latitude,end_longitude) <= 50000:
        raise HTTPException(422, 'Choose two different addresses within 50 km of each other.')
    now = utcnow()
    if depart_at is not None and (depart_at.tzinfo is None or not now < depart_at <= now + timedelta(days=7)):
        raise HTTPException(422, 'Choose a future departure within the next seven days.')
    coords = f'{start_latitude},{start_longitude}:{end_latitude},{end_longitude}'
    params = {'key':key,'traffic':'true','routeType':'fastest','travelMode':'car','computeTravelTimeFor':'all','routeRepresentation':'summaryOnly'}
    if depart_at is not None: params['departAt'] = depart_at.astimezone(timezone.utc).isoformat()
    data = get_json(TOMTOM+coords+'/json', params)
    try:
        s = data['routes'][0]['summary']
        length, travel, delay = (s[k] for k in ('lengthInMeters','travelTimeInSeconds','trafficDelayInSeconds'))
        if not all(type(v) in (int,float) and math.isfinite(v) and v >= 0 for v in (length,travel,delay)) or travel <= 0 or length <= 0:
            raise ValueError()
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, 'The traffic provider did not return a usable route estimate.') from None
    if depart_at is not None:
        free=s.get('noTrafficTravelTimeInSeconds')
        delay=max(0,travel-free) if type(free) in (int,float) and math.isfinite(free) and free>=0 else None
    return {'source':'TomTom Routing API','data_status':'predicted' if depart_at else 'provider_estimate', 'is_live':False,
            'as_of':now.isoformat(),'forecast_time':depart_at.isoformat() if depart_at else None,
            'distance_m':length,'estimated_travel_seconds':travel,'estimated_delay_seconds':delay,
            'average_speed_kmh':length/travel*3.6, 'departure_time':s.get('departureTime'),'arrival_time':s.get('arrivalTime')}


def collection(items, **meta):
    return {'items':items[:50], 'pagination':{'total':len(items),'limit':50,'offset':0,'has_more':len(items)>50},'as_of':utcnow().isoformat(),**meta}


def epoch_date(value):
    try: return datetime.fromtimestamp(value/1000, timezone.utc).isoformat() if type(value) in (int,float) else None
    except (ValueError, OverflowError, OSError): return None


def municipal_restrictions(lat, lon, radius):
    if not inside(lat,lon,TORONTO_BOUNDS):
        raise HTTPException(422,'City road restrictions currently cover Toronto only. Choose a Toronto address or search community reports instead.')
    data = get_json(TORONTO_ROADS, {'f':'json','where':'1=1','geometry':f'{lon},{lat}','geometryType':'esriGeometryPoint','inSR':4326,'outSR':4326,'spatialRel':'esriSpatialRelIntersects','distance':radius,'units':'esriSRUnit_Meter','returnGeometry':'true','outFields':'OBJECTID,MAIN_ROAD,AT_ROAD,FROM_ROAD,TO_ROAD,ROAD_RESTRICTION_TYPE,ISSUETYPE,DESCRIPTION,NOTE,INFO_UPDATED,START_DATE_TIME,END_DATE_TIME','resultRecordCount':4000})
    if 'error' in data or not isinstance(data.get('features'),list) or data.get('exceededTransferLimit'):
        raise HTTPException(502,'The city road restriction feed did not return a complete result.')
    items=[]
    for feature in data['features']:
        if not isinstance(feature,dict): continue
        a=feature.get('attributes') or {}; g=feature.get('geometry') or {}
        if not isinstance(a,dict) or not isinstance(g,dict): continue
        try:
            d=distance_m(lat,lon,float(g['y']),float(g['x']))
        except (KeyError,TypeError,ValueError): continue
        if not math.isfinite(d) or d>radius: continue
        items.append({'name':a.get('MAIN_ROAD') or 'Road restriction','restriction_type':a.get('ROAD_RESTRICTION_TYPE') or a.get('ISSUETYPE'), 'description':a.get('DESCRIPTION') or a.get('NOTE'), 'from_road':a.get('FROM_ROAD'), 'to_road':a.get('TO_ROAD'), 'cross_street':a.get('AT_ROAD'),'distance_m':round(d), 'updated_at':epoch_date(a.get('INFO_UPDATED')), 'starts_at':epoch_date(a.get('START_DATE_TIME')), 'ends_at':epoch_date(a.get('END_DATE_TIME'))})
    return collection(sorted(items,key=lambda i:i['distance_m']),source='City of Toronto — Current Road Restriction',data_status='municipal_feed',is_live=False,coverage='Toronto (municipal feed; not a complete record of every incident)')


def mapped_parking(lat,lon,radius):
    path=Path(os.getenv('CITY_PARKING_FILE','/city-data/parking.json'))
    try:
        if path.stat().st_size>20*1024*1024: raise ValueError()
        data=json.loads(path.read_text(encoding='utf-8'))
        if data['source']!=OSM_SOURCE or not isinstance(data['items'],list): raise ValueError()
    except (OSError,ValueError,KeyError,TypeError):
        raise HTTPException(503,'The parking location catalogue has not been imported. Ask the administrator to prepare city data.') from None
    if not any(inside(lat,lon,b) for b in data['coverage_bounds']):
        raise HTTPException(422,'This location is outside the imported parking catalogue. Choose a supported city.')
    items=[]
    for i in data['items']:
        d=distance_m(lat,lon,i['latitude'],i['longitude'])
        if d<=radius: items.append({**i,'distance_m':round(d)})
    return collection(sorted(items,key=lambda i:i['distance_m']),source=OSM_SOURCE,source_updated_at=data.get('retrieved_at'),data_status='mapped_locations',is_live=False)
