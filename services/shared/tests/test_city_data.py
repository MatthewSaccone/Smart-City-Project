"""Provider parsing and data provenance; all network responses mocked."""
from datetime import datetime, timezone, timedelta
import json
import sys
from pathlib import Path
import pytest
from fastapi import HTTPException
from shared import city_data as city


def test_route_provider_is_estimate_and_key_server_only(monkeypatch):
    monkeypatch.setenv('TOMTOM_API_KEY','test-placeholder')
    seen={}
    def fetch(url,params):
        seen.update(params)
        return {'routes':[{'summary':{'lengthInMeters':6400,'travelTimeInSeconds':840,'trafficDelayInSeconds':120}}]}
    monkeypatch.setattr(city,'get_json',fetch)
    value=city.route_estimate(43.65,-79.38,43.67,-79.4)
    assert value['source']=='TomTom Routing API' and not value['is_live']
    assert value['estimated_delay_seconds']==120 and 'key' not in value and seen['traffic']=='true'
    value=city.route_estimate(43.65,-79.38,43.67,-79.4,datetime.now(timezone.utc)+timedelta(hours=1))
    assert value['data_status']=='predicted' and seen['departAt']


def test_route_without_key_and_bad_payload(monkeypatch):
    monkeypatch.delenv('TOMTOM_API_KEY',raising=False)
    with pytest.raises(HTTPException) as exc:city.route_estimate(43.65,-79.38,43.67,-79.4)
    assert exc.value.status_code==503
    monkeypatch.setenv('TOMTOM_API_KEY','test-placeholder')
    monkeypatch.setattr(city,'get_json',lambda *_: {'routes':[]})
    with pytest.raises(HTTPException) as exc:city.route_estimate(43.65,-79.38,43.67,-79.4)
    assert exc.value.status_code==502


def test_route_same_place_and_past_departure(monkeypatch):
    monkeypatch.setenv('TOMTOM_API_KEY','test-placeholder')
    with pytest.raises(HTTPException) as exc:city.route_estimate(43.65,-79.38,43.65,-79.38)
    assert exc.value.status_code==422
    with pytest.raises(HTTPException) as exc:city.route_estimate(43.65,-79.38,43.67,-79.4,datetime.now(timezone.utc)-timedelta(hours=1))
    assert exc.value.status_code==422


def test_municipal_coverage_distance_and_provenance(monkeypatch):
    monkeypatch.setattr(city,'get_json',lambda *_:{'features':[{'attributes':{'MAIN_ROAD':'Example street','DESCRIPTION':'Closure','INFO_UPDATED':1700000000000},'geometry':{'x':-79.38,'y':43.65}},{'attributes':{'MAIN_ROAD':'Far street'},'geometry':{'x':-79.5,'y':43.7}}]})
    result=city.municipal_restrictions(43.65,-79.38,1000)
    assert len(result['items'])==1 and result['items'][0]['name']=='Example street'
    assert result['items'][0]['updated_at'].startswith('2023-') and not result['is_live']
    with pytest.raises(HTTPException) as exc:city.municipal_restrictions(42.98,-81.25,1000)
    assert exc.value.status_code==422


def test_incomplete_city_feed_not_an_empty_success(monkeypatch):
    monkeypatch.setattr(city,'get_json',lambda *_:{'features':[],'exceededTransferLimit':True})
    with pytest.raises(HTTPException) as exc:city.municipal_restrictions(43.65,-79.38,1000)
    assert exc.value.status_code==502


def test_mapped_parking_preserves_unknown_capacity(monkeypatch,tmp_path):
    path=tmp_path/'parking.json';path.write_text(json.dumps({'source':city.OSM_SOURCE,'coverage_bounds':[city.TORONTO_BOUNDS],'items':[{'name':'Lot','latitude':43.65,'longitude':-79.38,'capacity':None}]}));monkeypatch.setenv('CITY_PARKING_FILE',str(path))
    assert city.mapped_parking(43.65,-79.38,1000)['items'][0]['capacity'] is None
    with pytest.raises(HTTPException) as exc:city.mapped_parking(42.98,-81.25,1000)
    assert exc.value.status_code==422
    path.unlink()
    with pytest.raises(HTTPException) as exc:city.mapped_parking(43.65,-79.38,1000)
    assert exc.value.status_code==503
