from fastapi import HTTPException
from shared import transitland_provider as tl
import pytest


def test_nearby_filter_and_identifier(monkeypatch):
    def mock(path, params):
        assert path == '/stops' and params['radius'] == 500
        return {'stops':[{'id':123,'stop_name':'Test stop','geometry':{'coordinates':[-81.25,42.98]},'stop_timezone':'America/Toronto'},
                         {'id':124,'geometry':{'coordinates':[-79.38,43.65]}}, {'id':125,'geometry':{'coordinates':['bad',42]}}]}
    monkeypatch.setattr(tl,'request',mock)
    data=tl.nearby_stops(42.98,-81.25,500)
    assert len(data['items'])==1 and data['items'][0]['stop_id']=='tl-123' and not data['is_live']


def test_departure_schedule_and_estimate(monkeypatch):
    def mock(path, params):
        assert path=='/stops/123/departures' and params['next']==3600
        return {'stops':[{'stop_name':'Test stop','stop_timezone':'Europe/London','departures':[
            {'departure':{'scheduled_utc':'2026-12-02T10:00:00','estimated_utc':'2026-12-02T10:05:00'},'trip':{'trip_headsign':'Test destination','route':{'route_short_name':'5','agency':{'agency_name':'Test agency'}}}},
            {'departure':{'scheduled_utc':'2026-12-02T10:10:00'},'trip':{'schedule_relationship':'STATIC'}},
            {'schedule_relationship':'CANCELED','departure':{'scheduled_utc':'2026-12-02T10:20:00'}}]}]}
    monkeypatch.setattr(tl,'request',mock)
    data=tl.arrivals('tl-123'); assert data['timezone']=='Europe/London' and len(data['items'])==2
    assert data['items'][0]['departure_at']=='2026-12-02T10:00:00+00:00'
    assert data['items'][0]['estimated_departure_at']=='2026-12-02T10:05:00+00:00'
    assert data['items'][0]['agency_name']=='Test agency' and data['items'][1]['estimated_departure_at'] is None
    assert data['data_status']=='scheduled_and_estimated' and not data['is_live']


def test_invalid_stop_and_missing_key(monkeypatch):
    monkeypatch.delenv('TRANSITLAND_API_KEY',raising=False)
    with pytest.raises(HTTPException) as exc: tl.arrivals('tl-../../secret')
    assert exc.value.status_code==422
    with pytest.raises(HTTPException) as exc: tl.request('/stops',{})
    assert exc.value.status_code==503


def test_empty_stops(monkeypatch):
    monkeypatch.setattr(tl,'request',lambda *a:{'stops':[]})
    assert tl.nearby_stops(51.5,-.12,500)['items']==[]
    with pytest.raises(HTTPException) as exc: tl.arrivals('tl-1')
    assert exc.value.status_code==404
