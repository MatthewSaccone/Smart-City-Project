"""Read a prebuilt GTFS timetable without pretending a scheduled time is live."""
import os
import math
import sqlite3
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from .city_data import collection, distance_m, inside, utcnow


def open_timetable():
    path=Path(os.getenv('CITY_GTFS_FILE','/city-data/transit.sqlite'))
    try:
        conn=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)
        conn.row_factory=sqlite3.Row
        meta=dict(conn.execute('SELECT key,value FROM metadata').fetchall())
        return conn,meta
    except (OSError,sqlite3.Error):
        if 'conn' in locals(): conn.close()
        raise HTTPException(503,'Published transit schedules have not been imported. Ask the administrator to prepare city data.') from None


def service_origin(day, zone):
    # GTFS time is measured from local noon minus twelve hours (on the UTC timeline).
    return datetime.combine(day,time(12),zone).astimezone(timezone.utc)-timedelta(hours=12)


def active_service(conn, day):
    day_str=day.strftime('%Y%m%d'); col=('mon','tue','wed','thu','fri','sat','sun')[day.weekday()]
    active={r[0] for r in conn.execute(f'SELECT service_id FROM calendar WHERE start_date<=? AND end_date>=? AND {col}=1',(day_str,day_str))}
    for sid,kind in conn.execute('SELECT service_id,exception_type FROM calendar_dates WHERE date=?',(day_str,)):
        if kind==1: active.add(sid)
        elif kind==2: active.discard(sid)
    return active


def context(conn,meta,now):
    zone=ZoneInfo(meta['timezone']); local=now.astimezone(zone); day=local.date(); ds=day.strftime('%Y%m%d')
    if not meta['valid_from']<=ds<=meta['valid_through']:
        raise HTTPException(503,'The imported transit timetable does not cover today. A current schedule must be downloaded.')
    return zone,day


def nearby_stops(lat,lon,radius,now=None):
    now=now or utcnow(); conn,meta=open_timetable()
    try:
        context(conn,meta,now)
        bounds=tuple(float(meta[k]) for k in ('min_lat','min_lon','max_lat','max_lon'))
        # Bounding rectangle describes imported data, not complete transit coverage.
        if not inside(lat,lon,bounds): raise HTTPException(422,'This address is outside the imported transit network. Choose a supported location.')
        dy=radius/111000; dx=radius/(111000*max(.01,math.cos(math.radians(lat))))
        rows=conn.execute('SELECT stop_id,name,latitude,longitude FROM stops WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?', (lat-dy,lat+dy,lon-dx,lon+dx))
        items=[]
        for r in rows:
            d=distance_m(lat,lon,r['latitude'],r['longitude'])
            if d<=radius: items.append({**dict(r),'distance_m':round(d)})
        return collection(sorted(items,key=lambda i:i['distance_m']), source=meta['source'],data_status='scheduled',is_live=False,schedule_valid_through=meta['valid_through'])
    finally: conn.close()


def arrivals(stop_id, now=None, window_minutes=60):
    now=now or utcnow(); conn,meta=open_timetable()
    try:
        zone,day=context(conn,meta,now); stop=conn.execute('SELECT name FROM stops WHERE stop_id=?',(stop_id,)).fetchone()
        if stop is None: raise HTTPException(404,'That stop is not in the imported timetable. Search for nearby stops again.')
        end=now+timedelta(minutes=window_minutes); items=[]
        # Previous service days can have stop_times after midnight (24:00+).
        for offset in (-2,-1,0,1):
            date=day+timedelta(days=offset); origin=service_origin(date,zone)
            active=active_service(conn,date)
            if not active: continue
            low=(now-origin).total_seconds(); high=(end-origin).total_seconds()
            for r in conn.execute('''SELECT t.trip_id,t.service_id,t.headsign,r.short_name,r.long_name,s.arrival,s.departure,s.pickup_type
                FROM stop_times s JOIN trips t ON t.trip_id=s.trip_id JOIN routes r ON r.route_id=t.route_id
                WHERE s.stop_id=? AND COALESCE(s.departure,s.arrival) BETWEEN ? AND ?''',(stop_id,low,high)):
                if r['service_id'] not in active or r['pickup_type']==1: continue
                value=lambda x: (origin+timedelta(seconds=x)).isoformat() if x is not None else None
                items.append({'route_name':r['short_name'] or r['long_name'],'destination':r['headsign'] or r['long_name'], 'arrival_at':value(r['arrival']),'departure_at':value(r['departure']),'display_at':value(r['departure'] if r['departure'] is not None else r['arrival'])})
        return collection(sorted(items,key=lambda i:i['display_at']),source=meta['source'],data_status='scheduled',is_live=False,stop_name=stop['name'],schedule_valid_through=meta['valid_through'])
    finally: conn.close()

