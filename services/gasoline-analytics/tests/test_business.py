from pathlib import Path
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.storage import Store, quote
from shared.testing_identity import EphemeralIdentity

CATALOG = Path(__file__).parents[1] / "catalogue/DEMO_ONLY.json"
QUERY = "?latitude=43.0096&longitude=-81.2737&radius_m=2500"
STATION = "/v1/gas-stations/demo-station-a"
COMPARE = "/v1/gas-prices/comparisons" + QUERY + "&fuel_type=regular_87"
BODY = {"fuel_type":"regular_87","price_per_litre":1.659,"currency":"CAD"}

@pytest.fixture
def api(monkeypatch,tmp_path):
    monkeypatch.setenv("S7_DATABASE_PATH",str(tmp_path/"gas.sqlite"))
    monkeypatch.setenv("S7_CATALOG_FILE",str(CATALOG))
    with EphemeralIdentity() as identity:
        for k,v in identity.environment().items(): monkeypatch.setenv(k,v)
        with TestClient(app) as client:
            yield client,identity

def auth(identity,key="report-key-001",**claims):
    return {"Authorization":"Bearer "+identity.token(**claims),"Idempotency-Key":key}

def test_search_empty_prices(api):
    c,i=api
    r=c.get("/v1/gas-stations"+QUERY,headers=auth(i))
    assert r.status_code==200
    data=r.json()
    assert len(data["items"])==2 and data["items"][0]["distance_m"]==0
    assert data["catalog_source"].startswith("synthetic")
    assert data["items"][0]["prices"]==[] and not data["is_live"]
    assert c.get("/v1/gas-stations?latitude=0&longitude=0&radius_m=1000",headers=auth(i)).json()["items"]==[]

def test_auth_and_write_permission(api):
    c,i=api
    assert c.post(STATION+"/price-reports",json=BODY).status_code==401
    assert c.post(STATION+"/price-reports",json=BODY,headers=auth(i,roles=[])).status_code==403
    assert c.post(STATION+"/price-reports",json=BODY,headers=auth(i,roles=["service"],permissions=["s7:read"])).status_code==403
    assert c.post(STATION+"/price-reports",json=BODY,headers=auth(i)).status_code==201

def test_submission_idempotency_privacy(api):
    c,i=api
    h=auth(i)
    first=c.post(STATION+"/price-reports",json=BODY,headers=h)
    assert first.status_code==201
    assert c.post(STATION+"/price-reports",json=BODY,headers=h).json()==first.json()
    assert c.post(STATION+"/price-reports",json={**BODY,"price_per_litre":1.7},headers=h).status_code==409
    result=c.get(STATION,headers=h).json()
    assert result["prices"][0]["price_report_id"]==first.json()["price_report_id"]
    assert result["last_accepted_report_at"]==first.json()["submitted_at"]
    assert "owner" not in str(result) and result["prices"][0]["observed_at"] is None

@pytest.mark.parametrize("change",[
    {"price_per_litre":0},{"price_per_litre":1.2345},{"price_per_litre":"1.23"},
    {"currency":"USD"},{"fuel_type":"invalid"},{"owner_id":"forged"},
    {"observed_at":"2026-11-01T00:00:00"},
])
def test_invalid_body(api,change):
    c,i=api
    r=c.post(STATION+"/price-reports",json={**BODY,**change},headers=auth(i))
    assert r.status_code==422 and r.json()["error"]["code"]=="VALIDATION_FAILED"

def test_filters_comparison_and_pagination(api):
    c,i=api
    h=auth(i)
    assert c.post(STATION+"/price-reports",json=BODY,headers=h).status_code==201
    assert c.get(COMPARE,headers=h).json()["summary"]["comparison_status"]=="insufficient_data"
    assert c.post("/v1/gas-stations/demo-station-b/price-reports",json={**BODY,"price_per_litre":1.699},headers=h).status_code==201
    out=c.get(COMPARE+"&limit=1",headers=h).json()
    assert len(out["items"])==1 and out["summary"]["eligible_station_count"]==2
    assert out["summary"]["mean_price_per_litre"]==1.679 and out["summary"]["spread_per_litre"]==0.04
    out=c.get("/v1/gas-stations"+QUERY+"&fuel_type=regular_87&max_price_per_litre=1.659",headers=h).json()
    assert len(out["items"])==1
    assert c.get("/v1/gas-stations"+QUERY+"&max_price_per_litre=1.659",headers=h).status_code==422
    assert c.get("/v1/gas-stations"+QUERY+"&fuel_type=regular_87&min_price_per_litre=2&max_price_per_litre=1",headers=h).status_code==422

def test_stale_reports(api):
    c,i=api
    data={**BODY,"observed_at":(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()}
    assert c.post(STATION+"/price-reports",json=data,headers=auth(i)).status_code==201
    assert c.get(STATION,headers=auth(i)).json()["prices"][0]["is_stale"]
    assert c.get(STATION+"?include_stale=false",headers=auth(i)).json()["prices"]==[]
    assert c.get(COMPARE,headers=auth(i)).json()["items"]==[]
    assert len(c.get(COMPARE+"&include_stale=true",headers=auth(i)).json()["items"])==1

def test_readiness_missing_catalogue(monkeypatch,tmp_path):
    monkeypatch.setenv("S7_DATABASE_PATH",str(tmp_path/"empty.sqlite"))
    monkeypatch.delenv("S7_CATALOG_FILE",raising=False)
    with TestClient(app) as c:
        assert c.get("/health").status_code==200
        assert c.get("/ready").status_code==503

def test_concurrent_idempotency_and_restart(tmp_path):
    path=tmp_path/"gas.sqlite"
    store=Store(path)
    store.initialize(CATALOG)
    now=datetime.now(timezone.utc)
    def submit(_):
        return Store(path).submit("demo-station-a","owner","same-key","regular_87",1659,None,now)["report_id"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids=list(pool.map(submit,range(16)))
    assert len(set(ids))==1
    restarted=Store(path)
    restarted.initialize()
    _,_,rows=restarted.snapshot()
    assert len(rows)==1 and rows[0]["report_id"]==ids[0]
    assert quote(rows[0],now+timedelta(hours=24))["is_stale"] is False
    assert quote(rows[0],now+timedelta(hours=24,seconds=1))["is_stale"] is True
