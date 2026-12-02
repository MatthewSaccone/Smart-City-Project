from fastapi import HTTPException
from shared import global_city_provider as p
import pytest

@pytest.mark.parametrize('lat,lon',[(43.65,-79.38),(35.68,139.76),(-33.87,151.21),(48.86,2.35)])
@pytest.mark.parametrize('kind,category',[('parking','7369,7313'),('fuel','7311')])
def test_coordinate_search(monkeypatch,lat,lon,kind,category):
    def mock(path,params):
        assert path==p.POI_PATH and params['lat']==lat and params['lon']==lon and params['categorySet']==category
        return {'summary':{'totalResults':90},'results':[{'id':'a','position':{'lat':lat,'lon':lon},'poi':{'name':'Example','categorySet':[{'id':7313}]},'address':{'freeformAddress':'Example address'}}, {'id':'far','position':{'lat':lat-1,'lon':lon}}, {'id':'bad','position':{'lat':True,'lon':lon}}]}
    monkeypatch.setattr(p,'get_json',mock)
    data=p.nearby_places(kind,lat,lon,500)
    assert len(data['items'])==1 and data['pagination']['has_more'] and not data['is_live']
    i=data['items'][0]; assert i['distance_m']==0 and i['address']=='Example address'
    if kind=='fuel': assert i['prices']==[] and 'station_id' not in i
    else: assert i['capacity'] is None and i['parking_type']=='parking garage'

def test_incident_dateline_and_dedup(monkeypatch):
    def mock(path,params):
        assert path==p.INCIDENT_PATH and params['timeValidityFilter']=='present'
        a,b,c,d=map(float,params['bbox'].split(',')); assert -180<=a<c<=180 and -90<=b<d<=90
        return {'incidents':[{'properties':{'id':'incident','iconCategory':9,'events':[{'description':'Roadworks'}],'delay':0},'geometry':{'type':'Point','coordinates':[179.999,0]}}]}
    monkeypatch.setattr(p,'get_json',mock)
    assert len(p.boxes(0,179.999,1000))==2
    result=p.incidents(0,179.999,1000); assert len(result['items'])==1 and result['items'][0]['restriction_type']=='Roadworks'
    assert result['items'][0]['delay_seconds']==0 and result['search_shape']=='bounding_box'

def test_empty_is_not_error_and_invalid_payload_is_error(monkeypatch):
    monkeypatch.setattr(p,'get_json',lambda *_:{'results':[]})
    assert p.nearby_places('fuel',0,0,500)['items']==[]
    with pytest.raises(HTTPException) as e: p.incidents(0,0,500)
    assert e.value.status_code==502

def test_invalid_location_and_missing_credentials(monkeypatch):
    monkeypatch.delenv('TOMTOM_API_KEY',raising=False)
    with pytest.raises(HTTPException) as e: p.nearby_places('fuel',91,0,500)
    assert e.value.status_code==422
    with pytest.raises(HTTPException) as e: p.nearby_places('parking',0,0,500)
    assert e.value.status_code==503
