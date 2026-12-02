"""Coordinate-based Transitland v2 integration. Provider data is not synthetic."""
import json
import math
import os
import re
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import httpx
from fastapi import HTTPException
from .city_data import distance_m, utcnow

BASE = 'https://transit.land/api/v2/rest'
SOURCE = 'Transitland (transit agency feeds)'
STOP_KEY = re.compile(r'(?:[0-9]{1,24}|s-[A-Za-z0-9~_-]{1,116})\Z')


def configured():
    return bool(os.getenv('TRANSITLAND_API_KEY', '').strip())


def request(path, params):
    key = os.getenv('TRANSITLAND_API_KEY', '').strip()
    if not key:
        raise HTTPException(503, 'Transitland is not configured.')
    try:
        with httpx.Client(timeout=3.5, follow_redirects=False) as client:
            with client.stream('GET', BASE + path, params=params, headers={'apikey':key,'Accept':'application/json'}) as response:
                if response.status_code in (401,403):
                    raise HTTPException(503, 'Transitland did not accept the configured API credentials or permissions.')
                if response.status_code == 429:
                    raise HTTPException(503, 'Transitland usage limit reached. Try again later.')
                if response.status_code == 404:
                    raise HTTPException(404, 'Transit stop no longer available. Search nearby stops again.')
                if response.status_code != 200:
                    raise HTTPException(503, 'Transitland is temporarily unavailable.')
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 4*1024*1024:
                        raise ValueError('response too large')
        result = json.loads(data)
        if not isinstance(result, dict) or not isinstance(result.get('stops'), list):
            raise ValueError('invalid response')
        return result
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, 'Transitland did not return usable data. Try again shortly.') from None


def obj(value):
    return value if isinstance(value, dict) else {}


def string(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def zone(value):
    if not isinstance(value,str): return 'UTC'
    try:
        ZoneInfo(value)
        return value
    except (ZoneInfoNotFoundError, ValueError):
        return 'UTC'


def utc_value(value):
    if not isinstance(value,str): return None
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        # Transitland explicitly names these fields *_utc, even when no offset is provided.
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)).isoformat()
    except (ValueError, OverflowError): return None


def result(items, payload, **meta):
    more = bool(obj(payload.get('meta')).get('after') or obj(payload.get('meta')).get('next'))
    return {'items':items[:50], 'pagination':{'limit':50,'offset':0,'has_more':more or len(items)>50},
            'as_of':utcnow().isoformat(),'source':SOURCE,'is_live':False,**meta}


def nearby_stops(lat,lon,radius):
    payload=request('/stops', {'lat':lat,'lon':lon,'radius':radius,'limit':50,'location_type':0})
    items=[]; seen=set()
    for stop in payload['stops']:
        stop=obj(stop)
        key=string(stop.get('onestop_id'))
        if not key or not STOP_KEY.fullmatch(key):
            identifier=stop.get('id')
            key=str(identifier) if type(identifier) is int and identifier>0 else ''
        if not STOP_KEY.fullmatch(key) or key in seen: continue
        try:
            x,y=obj(stop.get('geometry'))['coordinates'][:2]
            if not all(type(v) in (int,float) and math.isfinite(v) for v in (x,y)) or abs(x)>180 or abs(y)>90: continue
            d=distance_m(lat,lon,y,x)
        except (KeyError,ValueError,TypeError,IndexError): continue
        if d>radius: continue
        seen.add(key)
        items.append({'stop_id':'tl-'+key,'name':string(stop.get('stop_name')) or 'Unnamed stop',
                      'latitude':y,'longitude':x,'distance_m':round(d),'timezone':zone(stop.get('stop_timezone'))})
    return result(sorted(items,key=lambda i:i['distance_m']),payload,data_status='mapped_locations')


def arrivals(stop_id, window_minutes=60):
    key=stop_id[3:] if stop_id.startswith('tl-') else ''
    if not STOP_KEY.fullmatch(key):
        raise HTTPException(422, 'Search for a Transitland stop again before requesting departures.')
    payload=request('/stops/'+quote(key,safe='')+'/departures', {'next':window_minutes*60,'limit':50})
    if not payload['stops']: raise HTTPException(404,'Transit stop not found. Search nearby stops again.')
    stop=obj(payload['stops'][0]); departures=stop.get('departures')
    if not isinstance(departures,list): raise HTTPException(502,'Transitland did not return departure information.')
    items=[]
    for row in departures:
        row=obj(row); trip=obj(row.get('trip')); route=obj(trip.get('route')); agency=obj(route.get('agency'))
        a=obj(row.get('arrival')); d=obj(row.get('departure'))
        status=string(row.get('schedule_relationship')) or string(trip.get('schedule_relationship'))
        if status in ('CANCELED','SKIPPED','DELETED') or trip.get('schedule_relationship') in ('CANCELED','DELETED'): continue
        sa,sd=utc_value(a.get('scheduled_utc')),utc_value(d.get('scheduled_utc'))
        ea,ed=utc_value(a.get('estimated_utc')),utc_value(d.get('estimated_utc'))
        if status in ('STATIC','NO_DATA'): ea=ed=None
        display=ed or ea or sd or sa
        if not display: continue
        items.append({'route_name':string(route.get('route_short_name')) or string(route.get('route_long_name')) or string(route.get('route_id')),
                      'destination':string(trip.get('trip_headsign')) or string(route.get('route_long_name')),
                      'agency_name':string(agency.get('agency_name')),'arrival_at':sa,'departure_at':sd,
                      'estimated_arrival_at':ea,'estimated_departure_at':ed,'display_at':display,
                      'provider_updated_at':utc_value(trip.get('timestamp')),'data_status':'provider_estimate' if ea or ed else 'scheduled'})
    return result(sorted(items,key=lambda i:i['display_at']),payload,stop_name=string(stop.get('stop_name')) or 'Selected stop',
                  timezone=zone(stop.get('stop_timezone')),data_status='scheduled_and_estimated' if any(i['data_status']=='provider_estimate' for i in items) else 'scheduled')
