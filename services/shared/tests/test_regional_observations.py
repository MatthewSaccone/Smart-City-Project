from datetime import datetime, timezone, timedelta
from shared import regional_observations as r
from unittest.mock import patch

NOW=datetime(2026,12,2,7,tzinfo=timezone.utc)
def test_parking_fresh_and_zero_unknown():
    base={'position':{'lat':48.58,'lon':7.75},'total':100,'ts':NOW.isoformat(),'nom_parking':'Test facility'}
    with patch.object(r,'utcnow',return_value=NOW), patch.object(r,'get_json',return_value={'results':[{**base,'etat':1,'libre':30},{**base,'etat':0,'libre':0},{**base,'etat':3,'libre':0},{**base,'etat':2,'libre':20},{**base,'etat':1,'libre':40,'ts':(NOW-timedelta(hours=1)).isoformat()}]}):
        items=r.parking_occupancy(48.58,7.75,500)['items']
        assert [x['available_spaces'] for x in items]==[30,None,0,None,None]
        assert items[0]['occupancy_pct']==70
        assert items[2]['is_live'] is True

def test_uncovered_does_not_call_provider():
    with patch.object(r,'get_json') as request:
        for result in (r.parking_occupancy(42.98,-81.24,500),r.fuel_prices(42.98,-81.24,500)):
            assert result['data_status']=='outside_feed_coverage' and result['items']==[] and not result['is_live']
        request.assert_not_called()

def test_fuel_currency_timestamp_and_stale():
    row={'geom':{'lat':48.58,'lon':7.75},'adresse':'Rue Test','id':'A','sp95_prix':1.75,'sp95_maj':NOW.isoformat(),'gazole_prix':1.65,'gazole_maj':(NOW-timedelta(days=2)).isoformat(),'e10_prix':1.6,'e10_maj':NOW.isoformat(),'e10_rupture_type':'temporaire'}
    with patch.object(r,'utcnow',return_value=NOW),patch.object(r,'get_json',return_value={'results':[row]}) as req:
        result=r.fuel_prices(48.58,7.75,500)
        assert "distance(geom, geom'POINT(7.7500000 48.5800000)', 500.00 m)" in req.call_args.args[1]['where']
        prices=result['items'][0]['prices']; assert len(prices)==2
        assert {x['currency'] for x in prices}=={'EUR'}
        assert {x['fuel_type']:x['is_stale'] for x in prices}=={'Diesel':True,'SP95':False}
        assert result['is_live'] is False

def test_distance_filter_and_invalid_data():
    with patch.object(r,'get_json',return_value={'results':[{'position':{'lat':48.8,'lon':7.75}}, {'position':None}]}):
        assert r.parking_occupancy(48.58,7.75,500)['items']==[]
