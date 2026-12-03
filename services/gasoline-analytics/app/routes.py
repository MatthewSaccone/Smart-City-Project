"""Expose station catalogue searches, provider observations and authenticated price reports without mixing their provenance."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
import math
import json
import sqlite3
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from shared.auth import get_current_principal
from shared.global_city_provider import nearby_places
from shared.oilapi_provider import country_prices, station_prices
from shared.regional_observations import fuel_prices
from .storage import Fuel, now_utc, stamp, quote

router = APIRouter()
Sort = Literal["distance_m", "name", "price_per_litre", "submitted_at"]
Order = Literal["asc", "desc"]

class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fuel_type: Fuel
    price_per_litre: Decimal = Field(gt=0, le=20, decimal_places=3)
    currency: Literal["CAD"]
    observed_at: AwareDatetime | None = None

    @field_validator("price_per_litre", mode="before")
    @classmethod
    def numeric_price(cls, value):
        if isinstance(value, bool) or not isinstance(value, (float, int, Decimal)):
            raise ValueError("Price must be a JSON number")
        return value

def distance(lat, lon, a, b):
    x, y = math.radians(lat), math.radians(a)
    h = math.sin((y-x)/2)**2 + math.cos(x)*math.cos(y)*math.sin(math.radians(b-lon)/2)**2
    return 2 * 6371008.8 * math.asin(min(1, math.sqrt(h)))

def meta(source, now, items):
    quotes = [q for item in items for q in item["prices"]]
    return {"as_of":stamp(now), "source":"station_catalog_and_user_reports",
            "catalog_source":source, "data_status":"user_report" if quotes else "unavailable",
            "is_live":False, "is_stale":bool(quotes) and all(q["is_stale"] for q in quotes)}

def snapshot(request, now, include_stale):
    try:
        source, stations, latest = request.app.state.store.snapshot()
    except (LookupError, sqlite3.Error):
        raise HTTPException(503, "Station catalogue or report storage unavailable") from None
    grouped = defaultdict(list)
    for row in latest:
        grouped[row["station_id"]].append(quote(row, now))
    items = []
    for s in stations:
        all_quotes = grouped[s["station_id"]]
        prices = sorted([q for q in all_quotes if include_stale or not q["is_stale"]], key=lambda q:q["fuel_type"])
        fuels = json.loads(s["fuels"])
        fresh = [q for q in prices if not q["is_stale"]]
        coverage = ("unavailable" if not prices else "stale_only" if not fresh
                    else "available" if bool(fuels) and len(fresh) == len(fuels) else "partial")
        items.append({"station_id":s["station_id"],"name":s["name"],"address":s["address"],
                      "latitude":s["latitude"],"longitude":s["longitude"],"distance_m":None,
                      "available_fuel_types":fuels,"prices":prices,
                      "last_accepted_report_at":max((q["submitted_at"] for q in all_quotes),default=None),
                      "price_coverage_status":coverage,"is_stale":bool(prices) and not fresh})
    return source, items

def selected(item, fuel):
    return next((q for q in item["prices"] if q["fuel_type"] == fuel),None)

def filter_sort(items, lat, lon, radius, fuel, low, high, sort, order, require_quote=False):
    result=[]
    for item in items:
        d=distance(lat,lon,item["latitude"],item["longitude"])
        if d>radius or (fuel and item["available_fuel_types"] and fuel not in item["available_fuel_types"]):
            continue
        item["distance_m"]=round(d,3)
        q=selected(item,fuel)
        if require_quote or low is not None or high is not None:
            if not q: continue
            price=Decimal(str(q["price_per_litre"]))
            if low is not None and price<low or high is not None and price>high: continue
        result.append(item)
    def key(item):
        if sort in ("price_per_litre","submitted_at"):
            q=selected(item,fuel)
            return q[sort] if q else None
        return item[sort].casefold() if sort=="name" else item[sort]
    result.sort(key=lambda i:i["station_id"])
    known=[i for i in result if key(i) is not None]
    missing=[i for i in result if key(i) is None]
    known.sort(key=key,reverse=order=="desc")
    return known+missing

def pagination(items, limit, offset):
    return {"limit":limit,"offset":offset,"total":len(items),"has_more":offset+limit<len(items)}

# External station identifiers are not interchangeable with local catalogue IDs.
@router.get("/v1/gas-stations/provider/nearby")
def provider_stations(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return nearby_places('fuel',latitude,longitude,radius_m)

@router.get("/v1/gas-stations/provider/prices")
def provider_prices(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return fuel_prices(latitude,longitude,radius_m)

# Country estimates are not individual station observations.
@router.get("/v1/gas-prices/oilapi/country")
def oilapi_country(country: str=Query(min_length=2,max_length=2)):
    return country_prices(country)

# Preserve the provider’s timestamp and price units rather than claiming a live reading.
@router.get("/v1/gas-prices/oilapi/stations")
def oilapi_stations(latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),radius_m:float=Query(gt=0,le=10000)):
    return station_prices(latitude,longitude,radius_m)

@router.get("/v1/gas-stations")
def stations(request:Request, latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),
             radius_m:float=Query(gt=0,le=25000),fuel_type:Fuel|None=None,
             min_price_per_litre:Decimal|None=Query(None,gt=0,le=20,decimal_places=3),
             max_price_per_litre:Decimal|None=Query(None,gt=0,le=20,decimal_places=3),
             include_stale:bool=True,sort_by:Sort="distance_m",sort_order:Order="asc",
             limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0)):
    if not fuel_type and (min_price_per_litre is not None or max_price_per_litre is not None or sort_by in ("price_per_litre","submitted_at")):
        raise HTTPException(422,"Fuel type required for price/time filters and sorting")
    if min_price_per_litre is not None and max_price_per_litre is not None and min_price_per_litre>max_price_per_litre:
        raise HTTPException(422,"Minimum price must not exceed maximum")
    now=now_utc()
    source,items=snapshot(request,now,include_stale)
    items=filter_sort(items,latitude,longitude,radius_m,fuel_type,min_price_per_litre,max_price_per_litre,sort_by,sort_order)
    return {"items":items[offset:offset+limit],"pagination":pagination(items,limit,offset),**meta(source,now,items)}

@router.get("/v1/gas-stations/{station_id}")
def station(request:Request,station_id:str,include_stale:bool=True):
    now=now_utc()
    source,items=snapshot(request,now,include_stale)
    item=next((i for i in items if i["station_id"]==station_id),None)
    if item is None: raise HTTPException(404,"Unknown station")
    return {**meta(source,now,[item]),**item}

@router.get("/v1/gas-prices/comparisons")
def comparison(request:Request,latitude:float=Query(ge=-90,le=90),longitude:float=Query(ge=-180,le=180),
               radius_m:float=Query(gt=0,le=25000),fuel_type:Fuel=Query(),
               include_stale:bool=False,sort_by:Literal["price_per_litre","distance_m","submitted_at"]="price_per_litre",
               sort_order:Order="asc",limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0)):
    now=now_utc()
    source,items=snapshot(request,now,include_stale)
    items=filter_sort(items,latitude,longitude,radius_m,fuel_type,None,None,sort_by,sort_order,True)
    prices=[Decimal(str(selected(i,fuel_type)["price_per_litre"])) for i in items]
    stats={"eligible_station_count":len(prices),"comparison_status":"available" if len(prices)>=2 else "insufficient_data",
           "min_price_per_litre":None,"max_price_per_litre":None,"mean_price_per_litre":None,"spread_per_litre":None}
    if len(prices)>=2:
        stats.update(min_price_per_litre=float(min(prices)),max_price_per_litre=float(max(prices)),
                     mean_price_per_litre=float(round(sum(prices)/len(prices),3)),spread_per_litre=float(max(prices)-min(prices)))
    rows=[{"station_id":i["station_id"],"name":i["name"],"distance_m":i["distance_m"],"quote":selected(i,fuel_type)} for i in items]
    return {**meta(source,now,items),"source":"user_reports","fuel_type":fuel_type,"currency":"CAD","price_unit":"CAD/L",
            "items":rows[offset:offset+limit],"pagination":pagination(rows,limit,offset),"summary":stats}

@router.post("/v1/gas-stations/{station_id}/price-reports",status_code=201)
def submit(request:Request,station_id:str,body:Report,
           idempotency_key:str=Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9_-]+$"),
           principal=Depends(get_current_principal)):
    now=now_utc()
    try:
        row=request.app.state.store.submit(station_id,principal.subject,idempotency_key,body.fuel_type,
              int(body.price_per_litre*1000),stamp(body.observed_at) if body.observed_at else None,now)
    except KeyError: raise HTTPException(404,"Unknown station") from None
    except FileExistsError: raise HTTPException(409,"IDEMPOTENCY_KEY_CONFLICT") from None
    except ValueError as exc: raise HTTPException(422,str(exc)) from None
    except sqlite3.Error: raise HTTPException(503,"Report storage unavailable") from None
    # Replay the original acceptance representation, including original freshness.
    return quote(row, datetime.fromisoformat(row["submitted_at"].replace("Z","+00:00")))
