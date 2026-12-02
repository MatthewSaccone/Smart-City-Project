from datetime import datetime, timezone
import pytest
from fastapi import HTTPException
from shared import oilapi_provider as p

def test_country(monkeypatch):
    monkeypatch.setattr(p,"fetch",lambda *a: {"country":"CA","fuels":[{"fuel":"diesel","price":1.5,"currency":"CAD","unit":"litre","date":"2026-12-01"}]})
    r=p.country_prices("ca"); assert r["is_live"] is False and r["items"][0]["price"]==1.5

def test_station(monkeypatch):
    monkeypatch.setattr(p,"fetch",lambda *a: [{"brand":"Test","distance_km":.5,"prices":[{"fuel":"diesel","price":2,"currency":"EUR","unit":"litre"}]}])
    assert p.station_prices(48,7,1000)["items"][0]["distance_m"]==500

def test_no_data(monkeypatch):
    monkeypatch.setattr(p,"fetch",lambda *a: None)
    assert p.country_prices("CA")["data_status"]=="no_data"

def test_quota(monkeypatch,tmp_path):
    monkeypatch.setenv("S7_DATABASE_PATH",str(tmp_path/"gasoline.sqlite"))
    monkeypatch.setenv("OIL_API_DAILY_LIMIT","2")
    now=datetime(2026,12,2,tzinfo=timezone.utc)
    p.reserve(now); p.reserve(now)
    with pytest.raises(HTTPException) as e: p.reserve(now)
    assert e.value.status_code==429
    p.reserve(datetime(2026,12,3,tzinfo=timezone.utc))

def test_invalid_price():
    assert p.price_row({"price":None}) is None
    assert p.price_row({"price":True,"currency":"CAD","unit":"litre"}) is None
