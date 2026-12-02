"""Prepare real local map catalogues and an independently published GTFS schedule.
No credentials, synthetic records, or inferred prices/capacity/fuel grades.
Run once on the host. Source data stays in ignored data/city/.
"""
import argparse
from contextlib import closing
import csv
import datetime as dt
import io
import json
import math
import sqlite3
import tempfile
import time
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile, BadZipFile

ROOT=Path(__file__).resolve().parents[1]
BOUNDS={'toronto':(43.55,-79.65,43.86,-79.10),'london':(42.83,-81.42,43.10,-81.09)}
SOURCE='OpenStreetMap contributors (ODbL)'
OVERPASS_ENDPOINTS=('https://overpass.private.coffee/api/interpreter','https://overpass-api.de/api/interpreter')
TTC='https://open.toronto.ca/dataset/merged-gtfs-ttc-routes-and-schedules/'
TTC_ZIP='https://ckan0.cf.opendata.inter.prod-toronto.ca/dataset/b811ead4-6eaf-4adb-8408-d389fb5a069c/resource/c920e221-7a1c-488b-8c5b-6d8cd4e85eaf/download/completegtfs.zip'


def download(url,*,data=None,limit=80*1024*1024,timeout=90):
    req=Request(url,data=data,headers={'User-Agent':'SmartCityCourseProject/1.0','Accept':'*/*'})
    with urlopen(req,timeout=timeout) as response:
        raw=response.read(limit+1)
    if len(raw)>limit: raise ValueError('Download exceeded size limit')
    return raw


def atomic_json(path,data):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)


def parse_osm(payload,cities):
    if payload.get('remark') or not isinstance(payload.get('elements'),list): raise ValueError('Incomplete Overpass response; retry later')
    parking=[]; gas=[]; seen=set()
    for row in payload['elements']:
        tags=row.get('tags',{}); p=row if row.get('type')=='node' else row.get('center',{})
        try: lat,lon=float(p['lat']),float(p['lon']); oid=f"osm-{row['type']}-{int(row['id'])}"
        except (KeyError,ValueError,TypeError):continue
        if not math.isfinite(lat) or not math.isfinite(lon) or oid in seen:continue
        if not any(a<=lat<=c and b<=lon<=d for a,b,c,d in (BOUNDS[city] for city in cities)):continue
        if tags.get('access') in ('private','no'):continue
        seen.add(oid)
        addr=' '.join(str(tags[k]) for k in ('addr:housenumber','addr:street','addr:city') if tags.get(k)) or 'Address not listed'
        if tags.get('amenity')=='parking':
            cap=tags.get('capacity',''); cap=int(cap) if isinstance(cap,str) and cap.isdecimal() and 0<int(cap)<100000 else None
            parking.append({'facility_id':oid,'name':str(tags.get('name') or tags.get('operator') or 'Mapped parking facility')[:160],'address':addr,'latitude':lat,'longitude':lon,'capacity':cap,'parking_type':tags.get('parking'),'fee':tags.get('fee'),'access':tags.get('access')})
        elif tags.get('amenity')=='fuel':
            # OSM octane tags are typically RON, not Canadian AKI. Do not convert or guess gasoline grades.
            fuels=[] # OSM fuel coverage is incomplete; user reports can identify the observed grade.
            gas.append({'station_id':oid,'name':str(tags.get('name') or tags.get('brand') or tags.get('operator') or 'Mapped fuel station')[:200], 'address':addr[:300], 'latitude':lat,'longitude':lon,'available_fuel_types':fuels})
    if not parking or not gas: raise ValueError('No usable parking or fuel records returned; keep prior datasets')
    return parking,gas


def fetch_osm(cities):
    """Use sequential exact-tag queries, bounded fallback, and normal TLS validation."""
    elements=[]
    for city in cities:
        bounds=','.join(map(str,BOUNDS[city]))
        for amenity in ('parking','fuel'):
            query=f'[out:json][timeout:120];nwr["amenity"="{amenity}"]({bounds});out center;'
            errors=[]
            for index, endpoint in enumerate(OVERPASS_ENDPOINTS):
                print(f'Downloading {city} {amenity} from {endpoint} ...',flush=True)
                try:
                    payload=json.loads(download(endpoint,data=urlencode({'data':query}).encode(),limit=30*1024*1024,timeout=180))
                    if not isinstance(payload,dict) or payload.get('remark') or not isinstance(payload.get('elements'),list):
                        raise ValueError('Incomplete Overpass response')
                    elements.extend(payload['elements'])
                    print(f'Received {len(payload["elements"])} records.',flush=True)
                    break
                except (OSError,ValueError,URLError) as exc:
                    errors.append(f'{endpoint}: {exc}')
                    print(f'Overpass request failed: {exc}',file=sys.stderr,flush=True)
                    if isinstance(exc,HTTPError) and exc.code not in (408,429,500,502,503,504):
                        raise RuntimeError(f'Overpass rejected {city} {amenity}: {exc}') from exc
                    if index+1<len(OVERPASS_ENDPOINTS):
                        time.sleep(10)
            else:
                raise RuntimeError(f'Could not retrieve {city} {amenity}. Existing catalogues were not replaced. Retry later or use --osm-json. '+ '; '.join(errors))
    return {'elements':elements}


def prepare_osm(out,cities,raw_path=None):
    if raw_path: raw=json.loads(raw_path.read_text(encoding='utf-8'))
    else: raw=fetch_osm(cities)
    parking,gas=parse_osm(raw,cities)
    meta={'source':SOURCE,'retrieved_at':dt.datetime.now(dt.timezone.utc).isoformat(),'coverage_bounds':[BOUNDS[c] for c in cities],'license':'https://www.openstreetmap.org/copyright'}
    atomic_json(out/'parking.json',{**meta,'items':parking});atomic_json(out/'gasoline.json',{**meta,'stations':gas}); print(f'Prepared {len(parking)} parking facilities and {len(gas)} fuel stations.')


def seconds(value):
    if not value:return None
    h,m,s=map(int,value.split(':'))
    if not 0<=h<72 or not 0<=m<60 or not 0<=s<60:raise ValueError('Unsupported GTFS stop time')
    return h*3600+m*60+s


def import_gtfs(zip_path,out,source='TTC published timetable (Open Government Licence – Toronto)'):
    # A separate database enables atomic timetable replacement without touching existing service data.
    out=Path(out); tmp=out.with_suffix('.tmp');tmp.unlink(missing_ok=True)
    try:
        with ZipFile(zip_path) as z, closing(sqlite3.connect(tmp)) as db:
            if sum(i.file_size for i in z.infolist())>800*1024*1024:raise ValueError('GTFS uncompressed size exceeds limit')
            def records(name,optional=False):
                if name not in z.namelist():
                    if optional:return
                    raise ValueError(f'Missing GTFS {name}')
                with z.open(name) as f:
                    yield from csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',newline=''))
            agencies=list(records('agency.txt'));zones={a['agency_timezone'] for a in agencies}
            if zones!={'America/Toronto'}:raise ValueError('Only Ontario schedules with America/Toronto agency timezone are supported')
            if any(records('frequencies.txt',True)):raise ValueError('Frequency-based schedules require a different adapter; no guessed times are generated')
            db.executescript('''CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE stops(stop_id TEXT PRIMARY KEY,name TEXT NOT NULL,latitude REAL NOT NULL,longitude REAL NOT NULL);
                CREATE TABLE routes(route_id TEXT PRIMARY KEY,short_name TEXT,long_name TEXT);
                CREATE TABLE trips(trip_id TEXT PRIMARY KEY,route_id TEXT,service_id TEXT,headsign TEXT);
                CREATE TABLE stop_times(stop_id TEXT,trip_id TEXT,arrival INTEGER,departure INTEGER,pickup_type INTEGER);
                CREATE TABLE calendar(service_id TEXT PRIMARY KEY,mon INTEGER,tue INTEGER,wed INTEGER,thu INTEGER,fri INTEGER,sat INTEGER,sun INTEGER,start_date TEXT,end_date TEXT);
                CREATE TABLE calendar_dates(service_id TEXT,date TEXT,exception_type INTEGER,PRIMARY KEY(service_id,date));''')
            def stop_rows():
                for r in records('stops.txt'):
                    if r.get('location_type','') not in ('','0'): continue
                    lat,lon=float(r['stop_lat']),float(r['stop_lon'])
                    if not (-90<=lat<=90 and -180<=lon<=180) or not r['stop_id'] or len(r['stop_id'])>128:raise ValueError('Invalid GTFS stop')
                    yield r['stop_id'],r['stop_name'],lat,lon
            db.executemany('INSERT INTO stops VALUES(?,?,?,?)',stop_rows())
            db.executemany('INSERT INTO routes VALUES(?,?,?)',((r['route_id'],r.get('route_short_name'),r.get('route_long_name')) for r in records('routes.txt')))
            db.executemany('INSERT INTO trips VALUES(?,?,?,?)',((r['trip_id'],r['route_id'],r['service_id'],r.get('trip_headsign')) for r in records('trips.txt')))
            def times():
                for r in records('stop_times.txt'):
                    a,d=seconds(r.get('arrival_time')),seconds(r.get('departure_time'))
                    if a is not None or d is not None:yield r['stop_id'],r['trip_id'],a,d,int(r.get('pickup_type') or 0)
            db.executemany('INSERT INTO stop_times VALUES(?,?,?,?,?)',times())
            db.executemany('INSERT INTO calendar VALUES(?,?,?,?,?,?,?,?,?,?)',((r['service_id'],*(int(r[k]) for k in ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')),r['start_date'],r['end_date']) for r in records('calendar.txt',True)))
            db.executemany('INSERT INTO calendar_dates VALUES(?,?,?)',((r['service_id'],r['date'],int(r['exception_type'])) for r in records('calendar_dates.txt',True)))
            db.executescript('CREATE INDEX stop_times_lookup ON stop_times(stop_id,departure,arrival);CREATE INDEX calendar_exception_date ON calendar_dates(date);')
            first,last=db.execute('SELECT MIN(a),MAX(b) FROM (SELECT start_date a,end_date b FROM calendar UNION ALL SELECT date,date FROM calendar_dates WHERE exception_type=1)').fetchone()
            if not first or not last:raise ValueError('No calendar coverage in feed')
            for x in (first,last):dt.datetime.strptime(x,'%Y%m%d')
            import zoneinfo
            today=dt.datetime.now(zoneinfo.ZoneInfo('America/Toronto')).strftime('%Y%m%d')
            if not first<=today<=last:raise ValueError(f'Feed does not cover today ({first} to {last}); download current schedules')
            bounds=db.execute('SELECT MIN(latitude),MIN(longitude),MAX(latitude),MAX(longitude) FROM stops').fetchone()
            if any(v is None for v in bounds) or not db.execute('SELECT 1 FROM stop_times LIMIT 1').fetchone():raise ValueError('Empty timetable')
            meta={'timezone':'America/Toronto','source':source,'valid_from':first,'valid_through':last,'retrieved_at':dt.datetime.now(dt.timezone.utc).isoformat(),**dict(zip(('min_lat','min_lon','max_lat','max_lon'),map(str,bounds)))}
            db.executemany('INSERT INTO metadata VALUES(?,?)',meta.items());db.commit()
        tmp.replace(out);print(f'Imported timetable valid {first} to {last}: {out}')
    finally:tmp.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--city',choices=BOUNDS,action='append');p.add_argument('--osm-json',type=Path,help='Use an existing Overpass JSON instead of downloading');p.add_argument('--skip-osm',action='store_true');group=p.add_mutually_exclusive_group();group.add_argument('--gtfs-zip',type=Path,help='Current official TTC schedule ZIP (not extracted)');group.add_argument('--download-ttc',action='store_true',help='Download the official merged TTC timetable');p.add_argument('--output',type=Path,default=ROOT/'data/city');args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    failures=[]
    try:
        if args.gtfs_zip:import_gtfs(args.gtfs_zip,args.output/'transit.sqlite')
        elif args.download_ttc:
            print('Downloading published TTC timetable ...',flush=True)
            with tempfile.TemporaryDirectory() as temp:
                path=Path(temp)/'ttc.zip';path.write_bytes(download(TTC_ZIP,limit=150*1024*1024,timeout=180));import_gtfs(path,args.output/'transit.sqlite')
        else:print('Transit: download the current official TTC ZIP from '+TTC+' and rerun with --skip-osm --gtfs-zip PATH.')
    except (OSError,ValueError,RuntimeError,sqlite3.Error,BadZipFile) as exc:
        failures.append(f'Transit import failed: {exc}')
    if not args.skip_osm:
        try:prepare_osm(args.output,args.city or ['toronto'],args.osm_json)
        except (OSError,ValueError,RuntimeError) as exc:failures.append(f'OSM import failed: {exc}')
    if failures:
        for failure in failures:print(failure,file=sys.stderr)
        raise SystemExit(1)

if __name__=='__main__':main()
