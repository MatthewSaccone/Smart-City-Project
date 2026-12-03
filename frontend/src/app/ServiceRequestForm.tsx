// Translate user-facing search choices into the corresponding service request parameters.
"use client";

import { useRef, useState, type FormEvent } from "react";
import { AddressSearch, useCityLocation, type Place } from "./CityShell";
import ServiceResult from "./ServiceResult";
import {realSearches, additionalSearches, priceStart, priceFallback} from "../lib/simple-searches.mjs";
// SIMPLE_SEARCHES_V1
const regionalObservations = true;

const labels: Record<string,string> = {regular_87:"Regular (87)",midgrade_89:"Midgrade (89)",premium_91:"Premium (91)",premium_93:"Premium (93)",diesel:"Diesel"};
const style="rounded-md border border-slate-300 p-2";
const fuelOptions=Object.entries(labels);
const initial: Record<string,string>={"live-traffic":"route","traffic-predictor":"history","construction-incidents":"community","parking-analytics":"parking","transit-analytics":"stops","weather-analytics":"current","gasoline-analytics":"search"};

type Selection={id:string;label:string;fuels?:string[]};
export default function ServiceRequestForm({serviceId,realMode=false}:{serviceId:string;realMode?:boolean}) {
  const {place}=useCityLocation();
  const [operation,setOperation]=useState(realMode&&serviceId==="construction-incidents"?"provider-incidents":realMode&&serviceId==="gasoline-analytics"?"provider-search":realMode&&serviceId==="traffic-predictor"?"route-forecast":initial[serviceId]||"");
  const [destination,setDestination]=useState<Place|null>(null);
  const [selection,setSelection]=useState<Selection|null>(null);
  const [radius,setRadius]=useState(serviceId==="gasoline-analytics"?"5000":"1000");
  const [fuel,setFuel]=useState("regular_87");
  const [forecast,setForecast]=useState("60");
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  type ResultEntry={data:unknown;operation:string;instance:string;mode:string;location:string};
  const [results,setResults]=useState<ResultEntry[]>([]);
  const lastWrite=useRef<{body:string;key:string}|null>(null);
  const route=serviceId==="live-traffic"||operation==="route-forecast";
  const isForecast=operation==="route-forecast"||operation==="forecast";
  const needsRadius=["oil-stations","history","provider-incidents","municipal","community","parking","local-parking","live-occupancy","stops","provider-search","provider-prices","search","compare"].includes(operation);
  const isIncidentReport=serviceId==="construction-incidents"&&operation==="report";
  const isGasReport=serviceId==="gasoline-analytics"&&operation==="report";
  const isIncidentDetail=serviceId==="construction-incidents"&&operation==="incident-detail";
  const isWrite=isIncidentReport||isGasReport;
  function changeOperation(next:string){setOperation(next);setMessage("");setResults([]);}
  function choose(row:Record<string,unknown>){
    const id=serviceId==="transit-analytics"?row.stop_id:serviceId==="construction-incidents"?row.incident_id:row.station_id;
    if(typeof id!=="string")return;
    const label=typeof row.name==="string"?row.name:id;
    const fuels=Array.isArray(row.available_fuel_types)?row.available_fuel_types.filter((v):v is string=>typeof v==="string"&&v in labels):[];
    setSelection({id,label,fuels});
    if(fuels.length&&!fuels.includes(fuel))setFuel(fuels[0]);
    changeOperation(serviceId==="transit-analytics"?"arrivals":serviceId==="construction-incidents"?"incident-detail":"report");
  }
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();if(busy)return;setMessage("");setResults([]);
    if(!place){setMessage("Search for and select an address on the map first.");return;}
    if(route&&!destination){setMessage("Search for and select a destination address first.");return;}
    if((operation==="arrivals"||isGasReport||isIncidentDetail)&&!selection){setMessage("Choose a stop or station from your nearby search results first.");return;}
    const form=new FormData(event.currentTarget);form.set("serviceId",serviceId);form.set("operation",operation);
    for(const [k,v] of Object.entries({latitude:place.latitude,longitude:place.longitude,start_latitude:place.latitude,start_longitude:place.longitude}))form.set(k,String(v));
    if(destination){form.set("destination_latitude",String(destination.latitude));form.set("destination_longitude",String(destination.longitude));}
    if(needsRadius)form.set("radius_m",radius);
    if(serviceId==="parking-analytics"){
      const dy=Number(radius)/111320,dx=Number(radius)/(111320*Math.max(.01,Math.cos(place.latitude*Math.PI/180)));
      for(const [k,v] of Object.entries({south:Math.max(-90,place.latitude-dy),north:Math.min(90,place.latitude+dy),west:Math.max(-180,place.longitude-dx),east:Math.min(180,place.longitude+dx)}))form.set(k,String(v));
    }
    if(isForecast){const date=forecast==="custom"?new Date(String(form.get("customTime")||"")):new Date(Date.now()+Number(forecast)*60000);if(!Number.isFinite(date.getTime())||date.getTime()<=Date.now()||date.getTime()>Date.now()+7*86400000){setMessage("Choose a future time within the next seven days.");return;}form.set("forecast_time_utc",date.toISOString());}
    if(operation==="arrivals"&&selection)form.set("stop_id",selection.id);
    if(isIncidentDetail&&selection)form.set("incident_id",selection.id);
    if(serviceId==="gasoline-analytics"){if(operation!=="oil-country"&&operation!=="oil-stations"&&operation!=="search"&&operation!=="provider-search"&&operation!=="provider-prices")form.set("fuel_type",fuel);if(isGasReport&&selection)form.set("station_id",selection.id);}
    if(isWrite){const body=JSON.stringify(Array.from(form.entries()));if(lastWrite.current?.body!==body)lastWrite.current={body,key:crypto.randomUUID()};form.set("idempotency_key",lastWrite.current.key);}
    setBusy(true);
    try{
      const entries: ResultEntry[]=[];
      const errors:string[]=[];
      let authFailed=false;
      async function run(op:string) {
        const payload=new FormData();form.forEach((value,key)=>payload.append(key,value));
        payload.set("operation",op);
        if(op==="oil-country"&&place?.countryCode)payload.set("oil_country",place.countryCode);
        try {
          const response=await fetch("/api/service-request",{method:"POST",body:payload});
          const data=await response.json().catch(()=>null);
          if(!response.ok||data===null){
            authFailed=response.status===401||response.status===403;
            errors.push(typeof data?.message==="string"?data.message:"A data source could not complete this search. Please try again.");
            return null;
          }
          entries.push({data,operation:op,instance:response.headers.get("X-Service-Instance")||"",mode:response.headers.get("X-Data-Mode")||"",location:place!.label});
          return data;
        } catch {errors.push("A data source could not be reached. Other available results are shown below.");return null;}
      }
      if(realMode&&serviceId==="gasoline-analytics"&&operation==="oil-stations") {
        // At most two OilAPI requests, and no retries on quota or provider errors.
        let op:string|null=priceStart(place,regionalObservations);
        while(op&&!authFailed){
          const data=await run(op);
          if(data===null)break;
          op=priceFallback(op,data,place.countryCode);
        }
      } else {
        await run(operation);
        if(realMode&&!authFailed)for(const op of additionalSearches(serviceId,operation,place,regionalObservations)) {
          await run(op);if(authFailed)break;
        }
      }
      setResults(entries);
      setMessage([...new Set(errors)].join(" "));
      if(isWrite&&entries.length)lastWrite.current=null;
    }catch{setMessage("The dashboard could not connect. Please try again.");}finally{setBusy(false);}
  }
  const legacyChoices:Record<string,[string,string][]>={
    "traffic-predictor":[...(realMode?[["route-forecast","Plan a future drive"] as [string,string]]:[]),["history","Typical traffic patterns"],["forecast","Local traffic model prediction"]],
    "construction-incidents":[...(realMode?[["provider-incidents","Current road incidents and restrictions"] as [string,string],["municipal","Toronto municipal restrictions (local feed)"] as [string,string]]:[]),["community","Community incident reports"],["report","Report a road incident"],...(selection?[["incident-detail","Selected community report"] as [string,string]]:[])],
    ...(realMode?{"parking-analytics":[["parking","Search nearby parking"],["live-occupancy","Check recent parking occupancy (where covered)"],["local-parking","Search imported parking catalogue"]] as [string,string][]}:{}),
    "weather-analytics":[["current","Current weather"],["weather-forecast","Next 24 hours"],["air","Air quality"]],
    "transit-analytics":[["stops","Find nearby stops"],...(selection?[["arrivals","Upcoming times at selected stop"] as [string,string]]:[])],
    "gasoline-analytics":[...(realMode?[["provider-search","Find nearby fuel stations"] as [string,string],["oil-country","View country fuel prices (OilAPI)"] as [string,string],["oil-stations","Find nearby reported prices (OilAPI)"] as [string,string],["provider-prices","Check current reported pump prices (where covered)"] as [string,string]]:[]),["search",realMode?"Imported catalogue (CAD price reports)":"Find nearby fuel stations"],["compare",realMode?"Compare local CAD reports":"Compare reported prices"],...(selection?[["report","Report a price at selected station"] as [string,string]]:[])],
  };
  const choices=realMode?realSearches:legacyChoices;
  const searchChoices=choices[serviceId]||[];
  const contextual=realMode&&["arrivals","incident-detail","report"].includes(operation);
  const backToSearch=()=>{setSelection(null);changeOperation(searchChoices[0]?.[0]||initial[serviceId]);};
  const title=({route:"Check traffic","route-forecast":"Estimate future travel",forecast:"Get prediction",history:"Find historical patterns","provider-incidents":"Find current road incidents",municipal:"Find road restrictions",community:"Find incident reports","incident-detail":"View incident details",parking:"Find parking","live-occupancy":"Check parking occupancy","local-parking":"Find mapped parking",stops:"Find nearby stops",arrivals:"Check upcoming times",current:"View current weather","weather-forecast":"View forecast",air:"Check air quality","provider-search":"Find fuel stations","oil-country":"View fuel prices","oil-stations":"Compare local fuel prices","provider-prices":"Check pump prices",search:"Find fuel stations",compare:"Compare prices",report:isIncidentReport?"Submit incident report":"Submit price report"} as Record<string,string>)[operation];
  return <>
    {!place&&<p className="city-notice" role="status">Select an address using the map's address search to begin.</p>}
    {route&&<div className="city-destination"><AddressSearch id="destination-address" label="Where are you going?" onSelect={setDestination}/>{destination?<p className="city-muted">Destination: {destination.label}</p>:<p className="city-muted">Search and select your destination.</p>}</div>}
    <form onSubmit={submit} className="mt-6 grid gap-4 rounded-xl bg-white p-6">
      <fieldset disabled={busy} className="grid gap-4 min-w-0">
      {(!realMode&&choices[serviceId]||realMode&&!contextual&&searchChoices.length>1)&&<label className="grid gap-1">What would you like to do?<select className={style} value={operation} onChange={e=>changeOperation(e.target.value)}>{searchChoices.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>}
      {contextual&&<button type="button" className="text-left text-sm font-semibold text-teal-700 underline" onClick={backToSearch}>Back to search</button>}

      {realMode&&operation==="oil-stations"&&<p className="city-muted">Compare reported prices for the same fuel grade, currency and unit. A country benchmark is shown when local prices are unavailable and the selected address includes a country. Prices may be delayed.</p>}
      {needsRadius&&<label className="grid gap-1">Search within<select className={style} value={radius} onChange={e=>setRadius(e.target.value)}>{[["250","250 m"],["500","500 m"],["1000","1 km"],["2000","2 km"],["5000","5 km"],["10000","10 km"]].map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>}
      {isForecast&&<label className="grid gap-1">When are you travelling?<select className={style} value={forecast} onChange={e=>setForecast(e.target.value)}><option value="15">In 15 minutes</option><option value="30">In 30 minutes</option><option value="60">In one hour</option><option value="120">In two hours</option><option value="1440">Tomorrow, same time</option><option value="custom">Choose date and time</option></select>{forecast==="custom"&&<input className={style} type="datetime-local" name="customTime" required aria-label="Departure date and time in your device time zone"/>}<span className="city-muted">Custom date and time use your device time zone. Estimates are not guaranteed travel times.</span></label>}
      {operation==="forecast"&&<p className="city-muted">The project's statistical prediction requires a validated local model. It is separate from provider route estimates.</p>}
      {operation==="arrivals"&&selection&&<p>Selected stop: <strong>{selection.label}</strong></p>}

      {isGasReport&&selection&&<p>Reporting a price at <strong>{selection.label}</strong>. Only report a price you actually observed.</p>}
      {serviceId==="gasoline-analytics"&&operation!=="oil-country"&&operation!=="oil-stations"&&operation!=="search"&&operation!=="provider-search"&&operation!=="provider-prices"&&<label className="grid gap-1">Fuel grade<select className={style} value={fuel} onChange={e=>setFuel(e.target.value)}>{fuelOptions.filter(([v])=>!isGasReport||!selection?.fuels?.length||selection.fuels.includes(v)).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>}
      {isGasReport&&<label className="grid gap-1">Observed price (CAD per litre)<input className={style} name="price_per_litre" type="number" min="0.001" max="20" step="0.001" placeholder="1.499" required/></label>}
      {isIncidentReport&&<><label className="grid gap-1">What happened?<select className={style} name="incident_type"><option value="construction">Construction or roadwork</option><option value="accident">Collision</option><option value="other_traffic">Other traffic disruption</option></select></label><label className="grid gap-1">Describe the issue<textarea className={style} name="description" minLength={10} maxLength={2000} placeholder="Describe the obstruction and nearby street. Do not include personal details." required rows={3}/></label><p className="city-muted">This submits an unverified community report, not an emergency alert. For an emergency, contact local emergency services.</p></>}
      {serviceId==="parking-analytics"&&realMode&&<p className="city-muted">Nearby facilities and available occupancy observations are shown together. Space counts and rates are unknown where providers do not supply them.</p>}
      {serviceId==="transit-analytics"&&<p className="city-muted">Select a nearby stop to see scheduled departures and provider estimates where available. Coverage varies by transit agency.</p>}
      <button type="submit" disabled={busy||!place} className="rounded-md bg-teal-700 px-4 py-2 font-semibold text-white disabled:opacity-50">{busy?"Working…":title}</button>
      {realMode&&serviceId==="construction-incidents"&&!contextual&&<button type="button" className="text-sm font-semibold text-teal-700 underline" onClick={()=>changeOperation("report")}>Report a road incident</button>}
      </fieldset>
      {message&&<p role="alert" className="text-sm text-red-700">{message}{message.includes("Sign in")&&<> <a className="underline" href="/sign-in">Sign in</a></>}</p>}
      {results.length>0&&<p className="text-xs text-slate-600">Results for {results[0].location}</p>}
      {results.map((result,i)=><ServiceResult key={result.operation+":"+i} serviceId={serviceId} operation={result.operation} data={result.data} instance={result.instance} dataMode={result.mode} onChoose={!busy&&((serviceId==="transit-analytics"&&result.operation==="stops")||(!realMode&&serviceId==="gasoline-analytics"&&result.operation==="search")||(serviceId==="construction-incidents"&&result.operation==="community"))?choose:undefined}/>)}
    </form>
  </>;
}
