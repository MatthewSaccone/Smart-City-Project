"""Exercise real GTFS import logic with a tiny deliberately synthetic test feed."""
import importlib.util
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo
import pytest
from fastapi import HTTPException
from shared import published_transit as transit

root=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('prepare_city_data',root/'scripts/prepare_city_data.py');prepare=importlib.util.module_from_spec(spec);spec.loader.exec_module(prepare)


def feed(tmp_path):
    local=datetime.now(ZoneInfo('America/Toronto')).date(); yesterday=(local-timedelta(days=1)).strftime('%Y%m%d');today=local.strftime('%Y%m%d');tomorrow=(local+timedelta(days=2)).strftime('%Y%m%d')
    path=tmp_path/'gtfs.zip'
    with ZipFile(path,'w') as z:
        z.writestr('agency.txt','agency_id,agency_name,agency_timezone\na,Test agency,America/Toronto\n')
        z.writestr('stops.txt','stop_id,stop_name,stop_lat,stop_lon\ns,Test stop,43.65,-79.38\nt,Other stop,43.651,-79.381\n')
        z.writestr('routes.txt','route_id,route_short_name,route_long_name\nr,5,Test route\n')
        z.writestr('trips.txt','route_id,service_id,trip_id,trip_headsign\nr,daily,t1,Example destination\nr,daily,t2,Overnight\nr,removed,t3,Should not appear\n')
        z.writestr('stop_times.txt','trip_id,arrival_time,departure_time,stop_id,pickup_type\nt1,08:15:00,08:16:00,s,0\nt2,25:15:00,25:16:00,s,0\nt3,08:10:00,08:11:00,s,0\n')
        z.writestr('calendar.txt',f'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\ndaily,1,1,1,1,1,1,1,{yesterday},{tomorrow}\nremoved,1,1,1,1,1,1,1,{yesterday},{tomorrow}\n')
        z.writestr('calendar_dates.txt',f'service_id,date,exception_type\nremoved,{today},2\n')
    return path,local


def test_import_and_nearby_arrivals(monkeypatch,tmp_path):
    path,local=feed(tmp_path);out=tmp_path/'schedule.sqlite';prepare.import_gtfs(path,out,source='Test schedule');monkeypatch.setenv('CITY_GTFS_FILE',str(out))
    zone=ZoneInfo('America/Toronto');now=transit.service_origin(local,zone)+timedelta(hours=8)
    stops=transit.nearby_stops(43.6505,-79.3805,1000,now);assert len(stops['items'])==2 and not stops['is_live']
    result=transit.arrivals('s',now);assert [i['destination'] for i in result['items']]==['Example destination'];assert result['data_status']=='scheduled'
    overnight=transit.service_origin(local-timedelta(days=1),zone)+timedelta(hours=25)
    assert [i['destination'] for i in transit.arrivals('s',overnight)['items']]==['Overnight']
    with pytest.raises(HTTPException) as exc:transit.arrivals('unknown',now)
    assert exc.value.status_code==404
    with pytest.raises(HTTPException) as exc:transit.arrivals('s',now+timedelta(days=40))
    assert exc.value.status_code==503


def test_osm_import_does_not_invent_capacity_or_fuel_grades():
    payload={'elements':[{'type':'node','id':1,'lat':43.65,'lon':-79.38,'tags':{'amenity':'parking'}},{'type':'node','id':2,'lat':43.65,'lon':-79.38,'tags':{'amenity':'fuel','brand':'Example'}},{'type':'node','id':3,'lat':43.65,'lon':-79.38,'tags':{'amenity':'parking','access':'private'}}]}
    parking,gas=prepare.parse_osm(payload,['toronto']);assert len(parking)==len(gas)==1;assert parking[0]['capacity'] is None and gas[0]['available_fuel_types']==[]
    with pytest.raises(ValueError):prepare.parse_osm({'elements':[],'remark':'timeout'},['toronto'])
