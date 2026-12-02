"""On-demand TomTom place and incident searches. No city whitelist or synthetic data."""
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from fastapi import HTTPException
from .city_data import distance_m, utcnow

BASE = 'https://api.tomtom.com'
POI_PATH = '/search/2/nearbySearch/.json'
INCIDENT_PATH = '/traffic/services/5/incidentDetails'
CATEGORIES = {'parking': '7369,7313', 'fuel': '7311'}
ICONS = {0:'Unknown incident',1:'Accident',2:'Fog',3:'Dangerous conditions',4:'Rain',5:'Ice',6:'Traffic jam',7:'Lane closure',8:'Road closure',9:'Roadworks',10:'Wind',11:'Flooding',14:'Broken-down vehicle'}


def configured():
    return bool(os.getenv('TOMTOM_API_KEY','').strip())


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_json(path, params):
    if path not in (POI_PATH, INCIDENT_PATH):
        raise ValueError('Unexpected provider path')
    key = os.getenv('TOMTOM_API_KEY','').strip()
    if not key:
        raise HTTPException(503, 'TomTom data provider is not configured.')
    # Never log the complete URL, forward application bearer tokens, or follow redirects.
    try:
        request = Request(BASE + path + '?' + urlencode({**params,'key':key}),
                          headers={'Accept':'application/json','User-Agent':'SmartCityCourseProject/1.0'})
        with build_opener(NoRedirect()).open(request, timeout=3.5) as response:
            raw = response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:
            raise ValueError('Oversized response')
        result=json.loads(raw)
        if not isinstance(result,dict):
            raise ValueError('Invalid response')
        return result
    except HTTPError as exc:
        if exc.code in (401,403):
            raise HTTPException(503,'TomTom did not accept the API key or product permissions.') from None
        if exc.code == 429:
            raise HTTPException(503,'TomTom usage limit reached. Try again later.') from None
        raise HTTPException(503,'TomTom could not complete the search for this area. Coverage or service availability may be limited.') from None
    except (URLError,OSError,ValueError,TypeError):
        raise HTTPException(503,'TomTom data is temporarily unavailable. Try again shortly.') from None


def obj(v): return v if isinstance(v,dict) else {}
def string(v): return v.strip() if isinstance(v,str) and v.strip() else None
def number(v): return v if type(v) in (int,float) and math.isfinite(v) and v>=0 else None


def coordinate(lat,lon):
    return type(lat) in (int,float) and type(lon) in (int,float) and math.isfinite(lat) and math.isfinite(lon) and abs(lat)<=90 and abs(lon)<=180


def validate(lat,lon,radius):
    if not coordinate(lat,lon) or number(radius) is None or not 0<radius<=10000:
        raise HTTPException(422,'Choose a valid location and a search distance up to 10 km.')


def result(items, source, status, more=False, **extra):
    return {'items':items[:50],'pagination':{'limit':50,'offset':0,'has_more':bool(more or len(items)>50)},
            'source':source,'data_status':status,'is_live':False,'as_of':utcnow().isoformat(),**extra}


def nearby_places(kind, lat, lon, radius):
    validate(lat,lon,radius)
    data=get_json(POI_PATH,{'lat':lat,'lon':lon,'radius':radius,'limit':50,'categorySet':CATEGORIES[kind]})
    if not isinstance(data.get('results'),list):
        raise HTTPException(502,'TomTom did not return a usable place catalogue.')
    items=[]; seen=set()
    for raw in data['results']:
        row=obj(raw); pos=obj(row.get('position')); poi=obj(row.get('poi')); address=obj(row.get('address'))
        a,b=pos.get('lat'),pos.get('lon'); ident=string(row.get('id'))
        if not ident or ident in seen or not coordinate(a,b): continue
        d=distance_m(lat,lon,a,b)
        if d>radius: continue
        seen.add(ident)
        # Stable provider ID is informational only; never used for CAD price submissions.
        item={'provider_id':ident,'name':string(poi.get('name')) or ('Parking facility' if kind=='parking' else 'Fuel station'),
              'address':string(address.get('freeformAddress')),'country':string(address.get('country')),
              'latitude':a,'longitude':b,'distance_m':round(d)}
        if kind=='parking':
            cats=poi.get('categorySet'); ids={obj(c).get('id') for c in cats if isinstance(obj(c).get('id'),int)} if isinstance(cats,list) else set()
            item['parking_type']='parking garage' if 7313 in ids else 'open parking area' if 7369 in ids else None
            item.update(capacity=None,fee=None)
        else:
            item.update(available_fuel_types=[],prices=[],price_coverage_status='unavailable')
        items.append(item)
    total=number(obj(data.get('summary')).get('totalResults'))
    return result(sorted(items,key=lambda i:i['distance_m']), 'TomTom Nearby Search API','mapped_locations',
                  more=total is not None and total>len(data['results']),coverage='Provider coverage varies by location',price_status='not_provided')


def boxes(lat,lon,radius):
    # Spherical bounding rectangle; split at the date line rather than wrapping invalid coordinates.
    delta=radius/6371008.8
    dy=math.degrees(delta); south=max(-90,lat-dy); north=min(90,lat+dy)
    if south<=-90 or north>=90:
        return [(-180,south,180,north)]
    dx=math.degrees(math.asin(min(1,math.sin(delta)/math.cos(math.radians(lat)))))
    west,east=lon-dx,lon+dx
    if west<-180: return [(west+360,south,180,north),(-180,south,east,north)]
    if east>180: return [(west,south,180,north),(-180,south,east-360,north)]
    return [(west,south,east,north)]


def incidents(lat,lon,radius):
    validate(lat,lon,radius)
    def fetch_box(box):
        return get_json(INCIDENT_PATH,{'bbox':','.join(str(v) for v in box),'timeValidityFilter':'present','language':'en-GB',
            'fields':'{incidents{type,geometry{type,coordinates},properties{id,iconCategory,events{description},startTime,endTime,from,to,length,delay,roadNumbers,timeValidity}}}'})
    bounds=boxes(lat,lon,radius)
    if len(bounds)==1: payloads=[fetch_box(bounds[0])]
    else:
        with ThreadPoolExecutor(max_workers=2) as pool: payloads=list(pool.map(fetch_box,bounds))
    items=[]; seen=set()
    for payload in payloads:
        if not isinstance(payload.get('incidents'),list):
            raise HTTPException(502,'TomTom did not return usable incident information.')
        for raw in payload['incidents']:
            row=obj(raw); p=obj(row.get('properties')); g=obj(row.get('geometry')); ident=string(p.get('id'))
            if not ident or ident in seen: continue
            seen.add(ident)
            events=p.get('events'); descriptions=[string(obj(e).get('description')) for e in events] if isinstance(events,list) else []
            kind=ICONS.get(p.get('iconCategory'),'Traffic incident') if type(p.get('iconCategory')) is int else 'Traffic incident'
            roads=p.get('roadNumbers'); road_names=', '.join(x for x in roads if isinstance(x,str)) if isinstance(roads,list) else ''
            coords=g.get('coordinates'); points=[coords] if g.get('type')=='Point' else coords if g.get('type')=='LineString' else []
            # Provider returns segments intersecting a rectangle, so do not discard a long segment because its endpoints are outside the radius.
            distances=[distance_m(lat,lon,pair[1],pair[0]) for pair in points if isinstance(pair,list) and len(pair)>=2 and coordinate(pair[1],pair[0])] if isinstance(points,list) else []
            items.append({'provider_id':ident,'name':road_names or string(p.get('from')) or kind,'restriction_type':kind,
                          'description':'; '.join(dict.fromkeys(x for x in descriptions if x)) or None,
                          'from_road':string(p.get('from')),'to_road':string(p.get('to')),
                          'distance_m':round(min(distances)) if distances else None,'starts_at':string(p.get('startTime')),
                          'ends_at':string(p.get('endTime')),'delay_seconds':number(p.get('delay')),
                          'length_m':number(p.get('length'))})
    return result(sorted(items,key=lambda i:i['distance_m'] if i['distance_m'] is not None else math.inf),
                  'TomTom Traffic API','provider_incident_feed',coverage='Current incidents intersecting a bounding area; coverage is not exhaustive',search_shape='bounding_box')
