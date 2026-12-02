"""Public regional observations. Never fabricate values or join unrelated provider IDs."""
from datetime import datetime, timezone, timedelta
import math
from fastapi import HTTPException
from .city_data import distance_m, utcnow, get_json
from .global_city_provider import validate, coordinate

PARKING_URL = 'https://data.strasbourg.eu/api/explore/v2.1/catalog/datasets/occupation-parkings-temps-reel/records'
FUEL_URL = 'https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/prix-des-carburants-en-france-flux-instantane-v2/records'
PARKING_SOURCE = 'Eurometropole de Strasbourg - real-time parking occupancy'
FUEL_SOURCE = 'French Ministry of Economy - Prix des carburants, flux instantane v2'
FUEL_TYPES = {'gazole':'Diesel','sp95':'SP95','sp98':'SP98','e10':'E10','e85':'E85','gplc':'LPG'}
# Application freshness thresholds, not guarantees by the data providers.
PARKING_MAX_AGE = timedelta(minutes=15)
PRICE_MAX_AGE = timedelta(hours=24)

def parse_time(value):
    if not isinstance(value,str): return None
    try:
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, OverflowError): return None

def fresh(value, now, maximum):
    dt=parse_time(value)
    return dt is not None and -timedelta(minutes=2)<=now-dt<=maximum

def point(row,key):
    pos=row.get(key)
    if not isinstance(pos,dict): return None
    lat,lon=pos.get('lat'),pos.get('lon')
    return (lat,lon) if coordinate(lat,lon) else None

def nearby_records(data, key, lat, lon, radius):
    if not isinstance(data,dict) or not isinstance(data.get('results'),list):
        raise HTTPException(502,'The public data feed returned an unexpected response.')
    items=[]
    for row in data['results']:
        if not isinstance(row,dict): continue
        pos=point(row,key)
        if pos is None: continue
        d=distance_m(lat,lon,*pos)
        if d<=radius: items.append((d,row,pos))
    return sorted(items,key=lambda x:x[0])

def envelope(items, source, now, coverage, status, more=False):
    return {'items':items[:50], 'pagination':{'limit':50,'offset':0,'has_more':more or len(items)>50},
            'source':source,'as_of':now.isoformat(),'data_status':status,
            'is_live':status=='recent_provider_observations','coverage':coverage}

def parking_occupancy(lat,lon,radius):
    validate(lat,lon,radius)
    now=utcnow()
    coverage='Strasbourg Eurometropole only; other areas are not covered by this feed.'
    # Coarse prefilter for the regional provider, not a global city whitelist.
    if not (48.25<=lat<=48.90 and 7.30<=lon<=8.10):
        return envelope([],PARKING_SOURCE,now,coverage,'outside_feed_coverage')
    data=get_json(PARKING_URL,{'limit':100})
    items=[]
    for d,row,pos in nearby_records(data,'position',lat,lon,radius):
        total,free,state=row.get('total'),row.get('libre'),row.get('etat')
        stamp=row.get('ts')
        valid_total=type(total) is int and total>0
        valid_free=valid_total and type(free) is int and 0<=free<=total
        recent=fresh(stamp,now,PARKING_MAX_AGE)
        # 0 = unknown, 1 = open, 2 = closed, 3 = full. Never infer full from unknown zero.
        available=recent and state in (1,3) and valid_free and (state!=3 or free==0)
        items.append({'name':row.get('nom_parking') or 'Parking facility','provider_id':str(row.get('idsurfs','')),
                      'latitude':pos[0],'longitude':pos[1],'distance_m':round(d),'capacity':total if valid_total else None,
                      'available_spaces':free if available else None,'occupied_spaces':total-free if available else None,
                      'occupancy_pct':round(100*(total-free)/total,1) if available else None,
                      'facility_status':{1:'open',2:'closed',3:'full'}.get(state,'unknown') if recent else 'unknown',
                      'observed_at':stamp if parse_time(stamp) else None,'is_live':available,
                      'data_status':'recent_observation' if available else 'stale_or_unavailable'})
    status='recent_provider_observations' if any(i['is_live'] for i in items) else 'no_recent_observations'
    return envelope(items,PARKING_SOURCE,now,coverage,status)

def fuel_prices(lat,lon,radius):
    validate(lat,lon,radius)
    now=utcnow()
    coverage='French government feed; metropolitan France and Corsica. Coverage is not guaranteed at every station.'
    if not (41.0<=lat<=51.3 and -5.5<=lon<=10.0):
        return envelope([],FUEL_SOURCE,now,coverage,'outside_feed_coverage')
    where=f"distance(geom, geom'POINT({lon:.7f} {lat:.7f})', {radius:.2f} m)"
    data=get_json(FUEL_URL,{'where':where,'limit':100,'order_by':f"distance(geom, geom'POINT({lon:.7f} {lat:.7f})') asc"})
    items=[]
    for d,row,pos in nearby_records(data,'geom',lat,lon,radius):
        prices=[]
        for key,label in FUEL_TYPES.items():
            value,stamp=row.get(key+'_prix'),row.get(key+'_maj')
            if type(value) not in (int,float) or not math.isfinite(value) or not 0<value<=20: continue
            if row.get(key+'_rupture_type') or row.get(key+'_rupture_debut'): continue
            if parse_time(stamp) is None: continue
            prices.append({'fuel_type':label,'price_per_litre':value,'currency':'EUR',
                           'observed_at':stamp,'is_stale':not fresh(stamp,now,PRICE_MAX_AGE)})
        address=', '.join(str(row[k]) for k in ('adresse','cp','ville') if row.get(k))
        items.append({'provider_id':str(row.get('id','')),'name':row.get('adresse') or 'Fuel station',
                      'address':address,'latitude':pos[0],'longitude':pos[1],'distance_m':round(d),'prices':prices})
    status='recent_provider_observations' if any(not p['is_stale'] for i in items for p in i['prices']) else 'no_recent_observations'
    count=data.get('total_count')
    return {**envelope(items,FUEL_SOURCE,now,coverage,status,type(count) is int and count>len(data['results'])),'is_live':False}
