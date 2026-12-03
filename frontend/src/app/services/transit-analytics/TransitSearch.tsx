// Support stop discovery and selected-stop arrival queries.
"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useCityLocation } from "@/app/CityShell";

type Route = { route_id: string; short_name: string; long_name: string | null; mode: string };
type Stop = { stop_id: string; name: string; distance_m: number | null; modes: string[]; route_ids: string[]; serving_routes: Route[] };
type Directory<T> = { items: T[]; pagination: { limit: number; offset: number; total: number; has_more: boolean };
  source: string; source_updated_at: string | null; schedule_valid_through: string; as_of: string };
type Location = { location_id: string; label: string; latitude: number; longitude: number; match_type: string; resolved_at: string | null };
type Locations = { items: Location[]; message: string; cached: boolean };
type Provenance = { last_live_update_at: string | null; source_updated_at: string | null; service_updated_at: string | null;
  is_live: boolean; is_stale: boolean; live_update_status: string; data_status: string; source: string };
type EventTime = { scheduled_at: string; estimated_at: string | null; display_at: string; basis: string; delay_seconds: number | null };
type Arrival = { trip_id: string; route_id: string; destination: string | null; arrival: EventTime | null; departure: EventTime | null };
type Board = { items: Arrival[]; provenance: Provenance; as_of: string; pagination: Directory<never>["pagination"] };
type Delay = { trip_id: string; event_type: string; event_at: string; delay_seconds: number };
type Alert = { disruption_id: string; kind: string; status: string; message: string; starts_at: string; ends_at: string | null; updated_at: string };
type Occupancy = { route_id: string; vehicle_id: string | null; occupancy_level: string; passenger_count: number | null;
  capacity: number | null; occupancy_percent: number | null; observed_at: string };
type Updates<T> = { items: T[]; coverage_status: string; provenance: Provenance; as_of: string; pagination: Directory<never>["pagination"] };
type Result<T> = { data: Updates<T> | null; message?: string };
type Related = { delays: Result<Delay>; disruptions: Result<Alert>; occupancy: Result<Occupancy> };
type Kind = "stops" | "routes" | "address";

const input = "w-full rounded-lg border border-slate-400 bg-white px-3 py-2 text-slate-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-800";
const button = "rounded-lg bg-teal-800 px-4 py-2 font-semibold text-white hover:bg-teal-900 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-teal-700 disabled:cursor-wait disabled:opacity-60";
const secondary = "rounded-lg border border-slate-400 bg-white px-4 py-2 font-semibold text-slate-800 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-teal-700 disabled:opacity-60";

function date(value: string | null) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "long" }).format(new Date(value)) : "Not supplied by the source";
}
function aged(provenance: Provenance, now: number) {
  return provenance.is_stale || (provenance.last_live_update_at !== null && now - Date.parse(provenance.last_live_update_at) > 60000);
}
function UpdateStatus({ data, now }: { data: { provenance: Provenance; as_of: string; coverage_status?: string }; now: number }) {
  const p = data.provenance;
  const stale = aged(p, now || Date.parse(data.as_of));
  const message = p.data_status === "simulated" ? "Simulated demonstration data; current conditions are not verified." :
    stale ? "Outdated live information. Use the published schedule and refresh for newer reports." :
    p.live_update_status === "unavailable" ? "Live updates unavailable. Published schedules remain useful." :
    p.is_live ? "Fresh live source at the time of this response." : "Published schedule; these times are not live predictions.";
  return <div className="space-y-1 text-sm text-slate-700">
    <p className="font-semibold">{message}</p>
    {data.coverage_status && <p>{data.coverage_status === "complete" ? "The source reports complete coverage for this category." :
      data.coverage_status === "partial" ? "Partial coverage: other service information may be missing." : "Coverage is unavailable for this category."}</p>}
    {p.data_status === "simulated" && stale && <p>Historical observations are outdated and are not used as current estimates.</p>}
    <p>Last live observation: {date(p.last_live_update_at)}</p>
    <p>Source update time: {date(p.source_updated_at)}</p>
    <p>Response data received by transit service: {date(p.service_updated_at)}</p>
    <p>Evaluated at: {date(data.as_of)}</p>
  </div>;
}
function Time({ value, label, stale }: { value: EventTime | null; label: string; stale: boolean }) {
  if (!value) return <p className="text-sm">No {label} scheduled at this stop.</p>;
  const live = value.basis === "live_estimate" && !stale;
  return <div className="space-y-1">
    <p><strong>{live ? "Estimated" : "Scheduled"} {label}:</strong> <time dateTime={live ? value.display_at : value.scheduled_at}>{date(live ? value.display_at : value.scheduled_at)}</time></p>
    {live && <p className="text-sm">Published time: {date(value.scheduled_at)}. {value.delay_seconds === 0 ? "Reported on time." :
      value.delay_seconds !== null ? `${Math.abs(value.delay_seconds)} seconds ${value.delay_seconds > 0 ? "late" : "early"}.` : "Delay unknown."}</p>}
    {stale && value.estimated_at && <p className="text-sm text-slate-600">Previous estimate is outdated: {date(value.estimated_at)}. Refresh to check again.</p>}
  </div>;
}
async function request<T>(body: Record<string, unknown>): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api/transit", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body), signal: AbortSignal.timeout(20000) });
  } catch (error) {
    throw new Error(error instanceof Error && ["TimeoutError", "AbortError"].includes(error.name) ?
      "Transit took too long to respond. Please try again." : "Could not connect to the dashboard. Check your connection and retry.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.message || "Transit could not complete the request. Please retry.");
  if (!data) throw new Error("Transit returned an unreadable response. Please retry.");
  return data as T;
}
async function optional<T>(action: string, scope: Record<string, unknown>): Promise<Result<T>> {
  try { return { data: await request<Updates<T>>({ action, ...scope }) }; }
  catch (error) { return { data: null, message: error instanceof Error ? error.message : "Reported information is unavailable." }; }
}

export default function TransitSearch() {
  const { place } = useCityLocation();
  const [kind, setKind] = useState<Kind>("stops");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("");
  const [radius, setRadius] = useState(1500);
  const [locations, setLocations] = useState<Locations | null>(null);
  const [locationId, setLocationId] = useState("");
  const [stops, setStops] = useState<Directory<Stop> | null>(null);
  const [routes, setRoutes] = useState<Directory<Route> | null>(null);
  const [chosenRoute, setChosenRoute] = useState<Route | null>(null);
  const [stop, setStop] = useState<Stop | null>(null);
  const [routeId, setRouteId] = useState("");
  const [windowMinutes, setWindowMinutes] = useState(60);
  const [startTime, setStartTime] = useState("");
  const [board, setBoard] = useState<Board | null>(null);
  const [related, setRelated] = useState<Related | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("Enter a stop name to begin, or switch to route or address search.");
  const [now, setNow] = useState(0);
  const boardPanel = useRef<HTMLElement>(null);
  const stopButton = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    // Re-evaluate displayed freshness without making background provider requests.
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => { if (board) boardPanel.current?.focus(); }, [board]);

  function clearBoard() {
    setBoard(null); setRelated(null); setError("");
    setStatus("Options changed. Submit your search or refresh arrivals to apply them.");
  }
  function clearResults() {
    setLocations(null); setLocationId(""); setStops(null); setRoutes(null); setChosenRoute(null); setStop(null);
    clearBoard(); setStatus("Submit your search to find matching stops, routes or destinations.");
  }
  function useMapLocation() {
    if (!place) return;
    clearResults(); setKind("address"); setQuery(place.label); setLocationId("map-selection");
    setLocations({ items: [{ ...place, location_id: "map-selection", match_type: "selected map point", resolved_at: null }],
      message: "Selected map point. Choose Find nearby stops to search this area.", cached: false });
    setStatus("Selected map point. Choose Find nearby stops to search this area.");
  }
  async function find(event?: FormEvent<HTMLFormElement>, offset = 0) {
    event?.preventDefault();
    setBusy("Searching transit…"); setError(""); clearBoard(); setStop(null); setStops(null); setChosenRoute(null);
    try {
      if (kind === "address") {
        setLocations(null); setLocationId(""); setRoutes(null);
        const result = await request<Locations>({ action: "locations", query });
        setLocations(result); setStatus(result.message);
      } else if (kind === "routes") {
        const result = await request<Directory<Route>>({ action: "routeNames", query, mode, offset });
        setRoutes(result); setStatus(result.items.length ? "Choose a route to see its advertised stops." : "No route matches. Try a route number or part of its name; the catalog has limited coverage.");
      } else {
        const result = await request<Directory<Stop>>({ action: "stopNames", query, mode, offset });
        setStops(result); setStatus(result.items.length ? "Choose your stop from the matches. No stop is selected automatically." : "No stop matches. Try part of a name, another mode or a nearby address. The catalog has limited coverage.");
      }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Search failed. Please retry."); }
    finally { setBusy(""); }
  }
  async function findNearby(offset = 0) {
    setBusy("Finding nearby transit stops…"); clearBoard(); setStops(null); setStop(null);
    try {
      const centre = locations?.items.find((item) => item.location_id === locationId);
      if (!centre) throw new Error("Choose a matching destination first.");
      const result = await request<Directory<Stop>>({ action: "nearby", latitude: centre.latitude, longitude: centre.longitude, radius_m: radius, mode, offset });
      setStops(result); setStatus(result.items.length ? "Choose a nearby stop to view arrivals." : "No stops match this area. Try a wider radius or another mode. The catalog may not cover this area.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Nearby stops could not be loaded."); }
    finally { setBusy(""); }
  }
  async function routeStops(route: Route, offset = 0) {
    setBusy("Loading stops served by this route…"); clearBoard(); setStop(null); setStops(null); setChosenRoute(route);
    try {
      const result = await request<Directory<Stop>>({ action: "routeStops", route_id: route.route_id, offset });
      setStops(result); setStatus(result.items.length ? `Choose a stop served by route ${route.short_name}.` : "No advertised stops are available for this route.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Route stops could not be loaded."); }
    finally { setBusy(""); }
  }
  async function loadBoard(selected: Stop, route: string, offset = 0) {
    setBusy("Loading arrivals and departures…"); clearBoard();
    try {
      const start = startTime ? new Date(startTime) : null;
      if (start && !Number.isFinite(start.getTime())) throw new Error("Choose a valid start time, or leave it blank for upcoming arrivals.");
      const scope = { stop_id: selected.stop_id, route_id: route };
      const result = await request<Board>({ action: "arrivals", ...scope, window_minutes: windowMinutes,
        ...(start ? { start_at: start.toISOString() } : {}), offset });
      setBoard(result); setStatus(result.items.length ? "Arrivals loaded. Check whether each time is scheduled or a live estimate." : "No arrivals or departures are listed in this window. Try another time, route or a longer window.");
      setBusy("Loading reported delays, disruptions and occupancy…");
      const [delays, disruptions, occupancy] = await Promise.all([
        optional<Delay>("delays", scope), optional<Alert>("disruptions", scope),
        route ? optional<Occupancy>("occupancy", { route_id: route }) : Promise.resolve({ data: null, message: selected.serving_routes.length ?
          "Choose one route above to view its reported vehicle occupancy." : "No advertised route is supplied for this stop; vehicle occupancy is unknown." }),
      ]);
      setRelated({ delays, disruptions, occupancy });
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Arrivals could not be loaded. Please retry."); }
    finally { setBusy(""); }
  }
  function pages(pagination: Directory<never>["pagination"], load: (offset: number) => void, label: string) {
    if (!pagination.has_more && pagination.offset === 0) return null;
    return <nav aria-label={label} className="flex flex-wrap items-center gap-3">
      <button className={secondary} disabled={Boolean(busy) || pagination.offset === 0} onClick={() => load(Math.max(0, pagination.offset - pagination.limit))}>Previous</button>
      <span className="text-sm">Page {Math.floor(pagination.offset / pagination.limit) + 1}</span>
      <button className={secondary} disabled={Boolean(busy) || !pagination.has_more} onClick={() => load(pagination.offset + pagination.limit)}>Next</button>
    </nav>;
  }
  const directory = stops || routes;
  const stale = board ? aged(board.provenance, now || Date.parse(board.as_of)) : false;
  const occupancyData = related?.occupancy.data;

  return <div className="space-y-6 [overflow-wrap:anywhere]" aria-busy={Boolean(busy)}>
    {place && <div className="space-y-2 rounded-lg border border-slate-300 bg-white p-4 text-sm">
      <p>Map location: {place.label}</p><button type="button" className={secondary} disabled={Boolean(busy)} onClick={useMapLocation}>Use map location for transit</button>
    </div>}
    <form onSubmit={find} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
      <fieldset disabled={Boolean(busy)} className="space-y-4">
        <legend className="mb-3 text-lg font-semibold">1. Find a stop, route or destination</legend>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="space-y-2"><span className="block font-medium">Search by</span>
            <select value={kind} onChange={(e) => { setKind(e.target.value as Kind); setQuery(""); clearResults(); }} className={input}>
              <option value="stops">Stop or station name</option><option value="routes">Route name or number</option><option value="address">Nearby address or place</option>
            </select>
          </label>
          <label className="space-y-2"><span className="block font-medium">Transport mode</span>
            <select value={mode} onChange={(e) => { setMode(e.target.value); clearResults(); }} className={input}>
              <option value="">All modes</option><option value="bus">Bus</option><option value="tram">Tram</option><option value="train">Train</option>
            </select>
          </label>
        </div>
        <div className="space-y-2">
          <label htmlFor="transit-query" className="block font-medium">{kind === "address" ? "Address, landmark or postal code" : kind === "routes" ? "Route name or number" : "Stop or station name"}</label>
          <input id="transit-query" type="search" required minLength={kind === "address" ? 3 : 1} maxLength={200} autoComplete="off" value={query}
            onChange={(e) => { setQuery(e.target.value); clearResults(); }} placeholder={kind === "address" ? "Street and city, or a complete address" : kind === "routes" ? "5 or Central Express" : "Central Station"}
            aria-describedby="transit-query-help" className={input} />
          <p id="transit-query-help" className="text-sm text-slate-600">{kind === "address" ? "Submitting sends this destination to Photon/komoot for OpenStreetMap geocoding. Check the city and choose a match. Postal-code coverage varies; no autocomplete or background lookups run." : "Search the loaded timetable by a full name or part of a name. Route numbers also work. No coordinates or stop IDs are needed."}</p>
        </div>
        <button className={button} type="submit">{kind === "address" ? "Find destination" : kind === "routes" ? "Find routes" : "Find stops"}</button>
      </fieldset>
    </form>
    <div aria-live="polite" aria-atomic="true" className="min-h-6 text-sm text-slate-700">{busy || status}</div>
    {error && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 text-red-900">{error}</div>}
    {locations && locations.items.length > 0 && <form onSubmit={(e) => { e.preventDefault(); void findNearby(); }} className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
      <fieldset disabled={Boolean(busy)} className="space-y-4">
        <legend className="mb-3 text-lg font-semibold">2. Choose the matching destination</legend>
        <p className="text-sm text-slate-600">No match is selected automatically. Street or city matches are approximate centres.{locations.cached ? " These cached matches retain their original lookup time." : ""}</p>
        {locations.items.map((location, index) => <label key={location.location_id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-slate-300 p-3">
          <input type="radio" name="transit-location" required value={location.location_id} checked={locationId === location.location_id} className="mt-1 h-4 w-4 accent-teal-800"
            onChange={() => { setLocationId(location.location_id); setStops(null); setStop(null); clearBoard(); }} />
          <span><span className="block font-medium">{location.label}</span><span className="text-sm text-slate-600">Match {index + 1} · {location.match_type}{location.resolved_at && <> · Located {date(location.resolved_at)}</>}</span></span>
        </label>)}
        <label className="block max-w-xs space-y-2"><span className="block font-medium">Search radius</span>
          <select value={radius} onChange={(e) => { setRadius(Number(e.target.value)); setStops(null); setStop(null); clearBoard(); }} className={input}>
            {[500, 1000, 1500, 3000, 5000, 20000].map((r) => <option key={r} value={r}>{r < 1000 ? `${r} metres` : `${r / 1000} km`}</option>)}
          </select>
        </label>
        <p className="text-sm text-slate-600">Distances are straight-line distances from the selected point. A matched address does not guarantee transit coverage.</p>
        <button className={button}>Find nearby stops</button>
      </fieldset>
    </form>}
    {directory && <div className="rounded-lg border border-slate-300 bg-white p-4 text-sm text-slate-700">
      {directory.source.startsWith("simulated:") ? <p className="font-semibold">Demonstration timetable. The bundled catalog contains example London, Ontario stops and one Toronto example; it is not an operator feed.</p> : <p className="font-semibold">Published timetable; directory entries are not live predictions.</p>}
      <p>Timetable source update: {date(directory.source_updated_at)}. Valid through {date(directory.schedule_valid_through)}.</p>
    </div>}
    {routes && <section aria-labelledby="transit-routes" className="space-y-4">
      <h2 id="transit-routes" className="text-xl font-bold">Matching routes</h2>
      {routes.items.length ? <ul className="grid gap-3 sm:grid-cols-2">{routes.items.map((route) => <li key={route.route_id} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <h3 className="font-semibold">Route {route.short_name}: {route.long_name || "Name not supplied"}</h3><p className="text-sm">{route.mode}</p>
        <button className={secondary} disabled={Boolean(busy)} onClick={() => { void routeStops(route); }} aria-label={`View stops for route ${route.short_name}`}>View served stops</button>
      </li>)}</ul> : <p>No route matches. Try another name, number or transport mode.</p>}
      {pages(routes.pagination, (offset) => { void find(undefined, offset); }, "Route result pages")}
    </section>}
    {stops && <section aria-labelledby="transit-stops" className="space-y-4">
      <h2 id="transit-stops" className="text-xl font-bold">{chosenRoute ? `Stops served by route ${chosenRoute.short_name}` : "Matching stops"}</h2>
      {stops.items.length ? <ul className="grid gap-3 sm:grid-cols-2">{stops.items.map((item) => <li key={item.stop_id} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <h3 className="text-lg font-semibold">{item.name}</h3><p className="text-sm">{item.modes.length ? item.modes.join(", ") : "Transport mode not supplied"} · {item.serving_routes.length ? `Routes ${item.serving_routes.filter((route) => item.route_ids.includes(route.route_id)).map((route) => route.short_name).join(", ")}` : "No advertised routes supplied"}{item.distance_m !== null ? ` · ${Math.round(item.distance_m)} metres away` : ""}</p>
        <button className={secondary} disabled={Boolean(busy)} aria-label={`View arrivals for ${item.name}`} onClick={(e) => {
          stopButton.current = e.currentTarget; setStop(item); setRouteId(chosenRoute?.route_id || ""); void loadBoard(item, chosenRoute?.route_id || "");
        }}>View arrivals and departures</button>
      </li>)}</ul> : <p>No stops match this search. Try fewer filters or a wider area; the catalog may not cover your destination.</p>}
      {pages(stops.pagination, (offset) => { if (chosenRoute) void routeStops(chosenRoute, offset); else if (kind === "address") void findNearby(offset); else void find(undefined, offset); }, "Stop result pages")}
    </section>}
    {stop && <form onSubmit={(e) => { e.preventDefault(); void loadBoard(stop, routeId); }} className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
      <fieldset disabled={Boolean(busy)} className="space-y-4">
        <legend className="mb-3 text-lg font-semibold">Arrivals at {stop.name}</legend>
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="space-y-2"><span className="block font-medium">Serving route</span>
            <select value={routeId} onChange={(e) => { setRouteId(e.target.value); clearBoard(); }} className={input}>
              <option value="">All serving routes (all modes)</option>{stop.serving_routes.map((route) => <option key={route.route_id} value={route.route_id}>{route.short_name} — {route.long_name || route.mode}</option>)}
            </select>
          </label>
          <label className="space-y-2"><span className="block font-medium">Time window</span>
            <select value={windowMinutes} onChange={(e) => { setWindowMinutes(Number(e.target.value)); clearBoard(); }} className={input}>
              {[15, 30, 60, 120, 180].map((minutes) => <option key={minutes} value={minutes}>{minutes} minutes</option>)}
            </select>
          </label>
          <label className="space-y-2"><span className="block font-medium">Start time (optional)</span><input type="datetime-local" value={startTime}
            onChange={(e) => { setStartTime(e.target.value); clearBoard(); }} aria-describedby="transit-time-help" className={input} /></label>
        </div>
        <p id="transit-time-help" className="text-sm text-slate-600">Leave start time blank for upcoming service. A chosen time uses your device timezone and must be within the next 24 hours and the published timetable. Times below include their timezone. Choose a single route to view vehicle occupancy.</p>
        <button className={button}>Refresh arrivals</button>
      </fieldset>
    </form>}
    {board && stop && <section ref={boardPanel} tabIndex={-1} aria-labelledby="transit-board" className="space-y-5 rounded-xl border-2 border-teal-800 bg-white p-5 focus:outline-2 focus:outline-offset-4 focus:outline-teal-800 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 id="transit-board" className="text-xl font-bold">{stop.name}: arrivals and departures</h2>
        <button className={secondary} disabled={Boolean(busy)} onClick={() => { setStop(null); clearBoard(); stopButton.current?.focus(); }}>Back to stops</button></div>
      <UpdateStatus data={board} now={now} />
      {board.items.length ? <ul className="space-y-3">{board.items.map((item) => <li key={`${item.trip_id}:${item.arrival?.scheduled_at}:${item.departure?.scheduled_at}`} className="space-y-3 rounded-lg border border-slate-300 p-4">
        <h3 className="font-semibold">Route {stop.serving_routes.find((route) => route.route_id === item.route_id)?.short_name || "not supplied"} · {item.destination || "Destination not supplied"}</h3>
        <Time value={item.arrival} label="arrival" stale={stale} /><Time value={item.departure} label="departure" stale={stale} />
      </li>)}</ul> : <p>No arrivals or departures are listed in this window. Try another time, route or a longer window. This is not a statement that service is cancelled.</p>}
      {pages(board.pagination, (offset) => { void loadBoard(stop, routeId, offset); }, "Arrival result pages")}
      {!related ? <p role="status">Loading reported updates. The timetable above is already available.</p> : <div className="space-y-5 border-t border-slate-300 pt-5">
        <section aria-labelledby="transit-delays" className="space-y-3"><h3 id="transit-delays" className="text-lg font-semibold">Reported delays</h3>
          {related.delays.data ? <><UpdateStatus data={related.delays.data} now={now} />
            {related.delays.data.items.length ? <ul>{related.delays.data.items.map((item, index) => <li key={`${item.trip_id}:${item.event_type}:${index}`}>Reported {item.event_type} delay: {item.delay_seconds} seconds · Event {date(item.event_at)}</li>)}</ul> : <p>{related.delays.data.coverage_status === "unavailable" ? "Delay data is unavailable; this does not mean all services are on time." : "No positive delays are reported in this dataset; coverage may be partial."}</p>}
            {related.delays.data.pagination.has_more && <p className="text-sm">Showing the first ten reported delays.</p>}</> : <p>{related.delays.message} Published timetable information remains available.</p>}
        </section>
        <section aria-labelledby="transit-disruptions" className="space-y-3"><h3 id="transit-disruptions" className="text-lg font-semibold">Disruptions and cancellations</h3>
          {related.disruptions.data ? <><UpdateStatus data={related.disruptions.data} now={now} />
            {related.disruptions.data.items.length ? <ul className="space-y-3">{related.disruptions.data.items.map((item) => <li key={item.disruption_id} className="rounded-lg border border-slate-300 p-3">
              <p className="font-semibold">{item.kind} · reported {item.status}</p><p>{item.message}</p><p className="text-sm">Starts {date(item.starts_at)}. {item.ends_at ? `Ends ${date(item.ends_at)}.` : "End not supplied."} Updated {date(item.updated_at)}.</p>
            </li>)}</ul> : <p>No matching alerts are recorded in this dataset; this does not guarantee disruption-free travel.</p>}
            {related.disruptions.data.pagination.has_more && <p className="text-sm">Showing the first ten alerts.</p>}</> : <p>{related.disruptions.message} Current disruption status is unknown; the timetable remains available.</p>}
        </section>
        <section aria-labelledby="transit-occupancy" className="space-y-3"><h3 id="transit-occupancy" className="text-lg font-semibold">Reported passenger occupancy</h3>
          {occupancyData ? <><UpdateStatus data={occupancyData} now={now} />
            {occupancyData.items.length ? <ul className="space-y-3">{occupancyData.items.map((item, index) => <li key={`${item.vehicle_id}:${index}`} className="space-y-1 rounded-lg border border-slate-300 p-3">
              <p>Reported congestion: <strong>{item.occupancy_level}</strong></p><p>Passenger count: {item.passenger_count ?? "unknown"}. Capacity: {item.capacity ?? "unknown"}. Occupancy: {item.occupancy_percent === null ? "unknown" : `${item.occupancy_percent}%`}.</p>
              <p className="text-sm">Observed {date(item.observed_at)}. {(!occupancyData.provenance.is_live || aged(occupancyData.provenance, now || Date.parse(occupancyData.as_of))) && "Current passenger occupancy is unknown."}</p>
            </li>)}</ul> : <p>Passenger occupancy is unavailable; empty results do not mean empty vehicles.</p>}
            {occupancyData.pagination.has_more && <p className="text-sm">Showing the first ten vehicle reports.</p>}</> : <p>{related.occupancy.message}</p>}
        </section>
      </div>}
    </section>}
    <footer className="border-t border-slate-300 pt-4 text-xs text-slate-600">Address lookup: © <a className="underline" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors (ODbL)</a>, via <a className="underline" href="https://photon.komoot.io/" target="_blank" rel="noreferrer">Photon/komoot</a>. Name and route searches use the transit timetable without external geocoding. This tool does not book journeys or guarantee that a service is running.</footer>
  </div>;
}
