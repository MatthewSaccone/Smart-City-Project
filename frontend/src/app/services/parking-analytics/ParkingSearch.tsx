// Support submitted-location parking search and selected-facility details.
"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useCityLocation } from "@/app/CityShell";

type Freshness = {
  data_status: "live" | "cached" | "simulated" | "unavailable";
  is_live: boolean; is_stale: boolean; source: string; service_updated_at: string | null;
};
type Occupancy = Freshness & {
  estimated_occupied_spaces: number | null; estimated_available_spaces: number | null;
  occupancy_ratio: number | null; congestion: string; observed_at: string | null;
};
type Price = Freshness & { currency: string | null; source_updated_at: string | null };
type Facility = { facility_id: string; name: string; facility_status: string; capacity: number };
type Location = { location_id: string; label: string; latitude: number; longitude: number; match_type: string; resolved_at: string | null };
type Locations = { items: Location[]; message: string; cached: boolean; attribution: string };
type Nearby = {
  items: (Facility & { distance_m: number; availability_status: string; occupancy: Occupancy;
    pricing: Price & { starting_rate_amount: number | null; starting_rate_unit: string | null } })[];
  pagination: { limit: number; offset: number; total: number | null; has_more: boolean };
  location: Omit<Location, "location_id"> & { location_id: string | null }; facility_source: string; attribution: string;
};
type Details = {
  facility: Facility; availability_status: string; occupancy: Occupancy; facility_source: string;
  pricing: Price & { rates: { rate_id: string; label: string; amount: number; unit: string }[];
    additional_fees: { fee_id: string; label: string; amount: number }[]; tax_included: boolean | null };
};

const input = "w-full rounded-lg border border-slate-400 bg-white px-3 py-2 text-slate-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700";
const button = "rounded-lg bg-blue-800 px-4 py-2 font-semibold text-white hover:bg-blue-900 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-700 disabled:cursor-wait disabled:opacity-60";
const secondary = "rounded-lg border border-slate-400 bg-white px-4 py-2 font-semibold text-slate-800 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-700 disabled:opacity-60";

function timestamp(value: string | null) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "long" }).format(new Date(value)) : "Not supplied by the source";
}
function money(amount: number, currency: string | null) {
  return new Intl.NumberFormat("en-CA", { style: "currency", currency: currency || "CAD", currencyDisplay: "code" }).format(amount);
}
function freshness(value: Freshness) {
  if (value.data_status === "unavailable") return "Unavailable";
  const source = value.data_status === "simulated" ? "Simulated demonstration data" : value.data_status === "cached" ? "Cached data" : "Live source";
  return `${source} · ${value.is_stale ? "Outdated" : "Within freshness window"}`;
}
function OccupancyInfo({ value }: { value: Occupancy }) {
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">{freshness(value)}</p>
      <p>{value.estimated_available_spaces === null ? "Available spaces: unknown" :
        `${value.is_live && !value.is_stale ? "Estimated available spaces" : "Last estimate of available spaces"}: ${value.estimated_available_spaces}`}</p>
      <p>{value.occupancy_ratio === null ? "Occupancy: unknown" : `Estimated occupancy: ${(value.occupancy_ratio * 100).toFixed(0)}% (${value.estimated_occupied_spaces} spaces)`}</p>
      <p>Congestion: {value.congestion}</p>
      {(!value.is_live || value.is_stale) && <p className="font-medium">Current availability is unknown. Check at the facility.</p>}
      <p>Observation time: <time dateTime={value.observed_at || undefined}>{timestamp(value.observed_at)}</time></p>
      <p className="text-slate-600">Received by parking service: {timestamp(value.service_updated_at)}</p>
    </div>
  );
}

async function requestParking<T>(data: Record<string, unknown>): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api/parking", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data), signal: AbortSignal.timeout(20000) });
  } catch (error) {
    throw new Error(error instanceof Error && ["TimeoutError", "AbortError"].includes(error.name) ?
      "Parking took too long to respond. Please try again." : "Could not connect to the dashboard. Check your connection and retry.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(result?.message || "Parking could not complete the request. Please try again.");
  if (!result) throw new Error("Parking returned an unreadable response. Please try again.");
  return result as T;
}

export default function ParkingSearch() {
  const { place } = useCityLocation();
  const [query, setQuery] = useState("");
  const [locations, setLocations] = useState<Locations | null>(null);
  const [selected, setSelected] = useState("");
  const [radius, setRadius] = useState(1000);
  const [facilityStatus, setFacilityStatus] = useState("");
  const [availability, setAvailability] = useState("");
  const [sort, setSort] = useState("distance_m");
  const [nearby, setNearby] = useState<Nearby | null>(null);
  const [details, setDetails] = useState<Details | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("Enter a destination to begin. Sign in using the link above if prompted.");
  const detailPanel = useRef<HTMLElement>(null);
  const detailTrigger = useRef<HTMLButtonElement | null>(null);

  useEffect(() => { if (details) detailPanel.current?.focus(); }, [details]);

  function clearResults() {
    setNearby(null); setDetails(null); setError("");
    setStatus("Choose a matching location and select Find parking to apply your search options.");
  }
  function useMapLocation() {
    if (!place) return;
    clearResults(); setQuery(place.label); setSelected("map-selection");
    setLocations({ items: [{ ...place, location_id: "map-selection", match_type: "map", resolved_at: null }],
      message: "Selected map point. Choose Find parking to search this area.", cached: false,
      attribution: "Coordinates selected from the Smart City map; no additional address lookup." });
    setStatus("Selected map point. Choose Find parking to search this area.");
  }
  async function findLocations(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy("Looking up your destination…"); setError(""); setLocations(null); setSelected(""); clearResults();
    try {
      const result = await requestParking<Locations>({ action: "locations", query });
      setLocations(result); setStatus(result.message);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Location search failed. Please try again."); }
    finally { setBusy(""); }
  }
  async function findParking(offset = 0) {
    setBusy("Finding nearby parking…"); setError(""); setDetails(null);
    try {
      const centre = locations?.items.find((item) => item.location_id === selected);
      if (!centre) throw new Error("Choose a matching location before searching for parking.");
      const result = await requestParking<Nearby>({ action: "nearby", latitude: centre.latitude, longitude: centre.longitude, radius_m: radius,
        facility_status: facilityStatus, availability_status: availability, sort_by: sort, offset });
      setNearby(result);
      setStatus(result.items.length ? `${result.items.length} parking facilities shown. Select a facility to view all listed rates.` :
        "No parking facilities match this search. Try a wider radius or fewer filters. The catalog may not cover this area.");
    } catch (cause) { setNearby(null); setError(cause instanceof Error ? cause.message : "Parking search failed. Please try again."); }
    finally { setBusy(""); }
  }
  async function viewDetails(facilityId: string, trigger: HTMLButtonElement) {
    detailTrigger.current = trigger;
    setBusy("Loading facility details…"); setError(""); setDetails(null);
    try {
      setDetails(await requestParking<Details>({ action: "details", facility_id: facilityId }));
      setStatus("Facility details loaded. Prices and occupancy may have different update times.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Facility details could not be loaded. Please retry."); }
    finally { setBusy(""); }
  }

  return (
    <div className="space-y-6" aria-busy={Boolean(busy)}>
      {place && <div className="space-y-2 rounded-lg border border-slate-300 bg-white p-4 text-sm">
        <p>Map location: {place.label}</p><button type="button" className={secondary} disabled={Boolean(busy)} onClick={useMapLocation}>Use map location for parking</button>
      </div>}
      <form onSubmit={findLocations} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <fieldset disabled={Boolean(busy)} className="space-y-4">
          <legend className="mb-3 text-lg font-semibold">1. Find your destination</legend>
          <div className="space-y-2">
            <label htmlFor="parking-address" className="block font-medium">Address, place or postal code</label>
            <input id="parking-address" name="address" type="search" autoComplete="off" required minLength={3} maxLength={200}
              value={query} placeholder="100 King Street W, Toronto, ON" aria-describedby="address-help location-privacy"
              onChange={(event) => { setQuery(event.target.value); setLocations(null); setSelected(""); clearResults(); setStatus("Submit your destination to find matching locations."); }} className={input} />
            <p id="address-help" className="text-sm text-slate-600">Include a street and city for a precise match. Postal codes and landmarks work where the provider has coverage. City or street matches give an approximate search centre.</p>
            <p id="location-privacy" className="text-sm text-slate-600">Submitting sends this destination to Photon/komoot for OpenStreetMap geocoding. Search runs only when you submit. No API key is needed.</p>
          </div>
          <button type="submit" className={button}>Find location</button>
        </fieldset>
      </form>

      <div aria-live="polite" aria-atomic="true" className="min-h-6 text-sm text-slate-700">{busy || status}</div>
      {error && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 text-red-900">{error}</div>}

      {locations && locations.items.length > 0 && (
        <form onSubmit={(event) => { event.preventDefault(); void findParking(); }} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
          <fieldset disabled={Boolean(busy)} className="space-y-5">
            <legend className="mb-3 text-lg font-semibold">2. Choose the matching location</legend>
            <p className="text-sm text-slate-600">Check the city and street. No match is selected automatically, even when only one is returned.{locations.cached ? " These cached location matches keep their original lookup time." : ""}</p>
            <div className="space-y-2">
              {locations.items.map((location, index) => (
                <label key={location.location_id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-slate-300 p-3 hover:bg-slate-50">
                  <input type="radio" name="parking-location" value={location.location_id} required checked={selected === location.location_id}
                    onChange={() => { setSelected(location.location_id); clearResults(); setStatus("Location selected. Choose your filters, then find parking."); }} className="mt-1 h-4 w-4 accent-blue-800" />
                  <span><span className="block font-medium">{location.label}</span><span className="block text-sm text-slate-600">Match {index + 1} · {location.match_type === "map" ? "Selected map point" : location.match_type === "address" ? "Address point" : "Approximate " + location.match_type + " centre"}{location.resolved_at && <> · Located {timestamp(location.resolved_at)}</>}</span></span>
                </label>
              ))}
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="space-y-2"><span className="block text-sm font-medium">Search radius</span>
                <select value={radius} onChange={(e) => { setRadius(Number(e.target.value)); clearResults(); }} className={input}>
                  {[250, 500, 1000, 2000, 5000].map((m) => <option key={m} value={m}>{m < 1000 ? `${m} metres` : `${m / 1000} km`}</option>)}
                </select>
              </label>
              <label className="space-y-2"><span className="block text-sm font-medium">Facility status</span>
                <select value={facilityStatus} onChange={(e) => { setFacilityStatus(e.target.value); clearResults(); }} className={input}>
                  <option value="">All statuses</option><option value="open">Open</option><option value="closed">Closed</option><option value="unknown">Unknown</option>
                </select>
              </label>
              <label className="space-y-2"><span className="block text-sm font-medium">Current availability</span>
                <select value={availability} onChange={(e) => { setAvailability(e.target.value); clearResults(); }} className={input}>
                  <option value="">All availability</option><option value="available">Estimated available</option><option value="full">Estimated full</option><option value="closed">Closed</option><option value="unknown">Unknown</option>
                </select>
              </label>
              <label className="space-y-2"><span className="block text-sm font-medium">Sort results</span>
                <select value={sort} onChange={(e) => { setSort(e.target.value); clearResults(); }} className={input}>
                  <option value="distance_m">Nearest first</option><option value="name">Name A–Z</option>
                </select>
              </label>
            </div>
            <p className="text-sm text-slate-600">Distances are straight-line distances from the selected point. Unknown availability includes simulated and outdated estimates. These are not reservations.</p>
            <button type="submit" className={button}>Find parking</button>
          </fieldset>
        </form>
      )}

      {nearby && (
        <section aria-labelledby="parking-results" className="space-y-4">
          <h2 id="parking-results" className="text-xl font-bold">Nearby parking</h2>
          <p className="text-sm text-slate-700">Near {locations?.items.find((item) => item.location_id === selected)?.label || nearby.location.label} · within {radius < 1000 ? `${radius} metres` : `${radius / 1000} km`}</p>
          <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">Catalog source: {nearby.facility_source}. The included demo catalog covers a few Toronto facilities; simulated rates and occupancy are examples. Check current prices and availability with the facility.</p>
          {nearby.items.length === 0 ? <p className="rounded-lg border border-slate-300 bg-white p-5">No parking facilities match this search. Try a wider radius or fewer filters. The catalog may not cover this area.</p> : (
            <ul className="grid gap-4 md:grid-cols-2">
              {nearby.items.map((facility) => (
                <li key={facility.facility_id}>
                  <article className="h-full space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="text-lg font-semibold">{facility.name}</h3>
                    <p className="text-sm">{Math.round(facility.distance_m)} metres away · Facility {facility.facility_status} · Availability {facility.availability_status}</p>
                    <p className="font-medium">{facility.pricing.starting_rate_amount === null ? "Listed price: unknown" : `Listed rate: ${money(facility.pricing.starting_rate_amount, facility.pricing.currency)} per ${facility.pricing.starting_rate_unit}`}</p>
                    <p className="text-sm text-slate-600">Pricing: {freshness(facility.pricing)}. See details for all rates and extra fees.</p>
                    <OccupancyInfo value={facility.occupancy} />
                    <button type="button" disabled={Boolean(busy)} onClick={(event) => { void viewDetails(facility.facility_id, event.currentTarget); }} className={secondary} aria-label={`View details for ${facility.name}`}>View rates and details</button>
                  </article>
                </li>
              ))}
            </ul>
          )}
          {(nearby.pagination.has_more || nearby.pagination.offset > 0) && <nav aria-label="Parking results pages" className="flex items-center gap-4">
            <button className={secondary} disabled={Boolean(busy) || nearby.pagination.offset === 0} onClick={() => { void findParking(Math.max(0, nearby.pagination.offset - nearby.pagination.limit)); }}>Previous</button>
            <span className="text-sm">Page {Math.floor(nearby.pagination.offset / nearby.pagination.limit) + 1}</span>
            <button className={secondary} disabled={Boolean(busy) || !nearby.pagination.has_more} onClick={() => { void findParking(nearby.pagination.offset + nearby.pagination.limit); }}>Next</button>
          </nav>}
        </section>
      )}

      {details && <section ref={detailPanel} tabIndex={-1} aria-labelledby="facility-details" className="space-y-4 rounded-xl border-2 border-blue-800 bg-white p-5 focus:outline-2 focus:outline-offset-4 focus:outline-blue-800 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="facility-details" className="text-xl font-bold">{details.facility.name}: facility details</h2>
          <button className={secondary} onClick={() => { setDetails(null); detailTrigger.current?.focus(); }}>Close details</button>
        </div>
        <p>Facility {details.facility.facility_status} · Capacity {details.facility.capacity} spaces · Current availability {details.availability_status}</p>
        <div className="grid gap-6 md:grid-cols-2">
          <section aria-labelledby="parking-rates" className="space-y-3">
            <h3 id="parking-rates" className="text-lg font-semibold">Fees and rates</h3>
            <p className="text-sm">{freshness(details.pricing)}</p>
            {details.pricing.rates.length ? <ul className="space-y-2">{details.pricing.rates.map((rate) => <li key={rate.rate_id}>{rate.label}: <strong>{money(rate.amount, details.pricing.currency)} per {rate.unit}</strong></li>)}</ul> : <p>Rates are unavailable. Ask the facility for current prices.</p>}
            <h4 className="font-semibold">Additional fees</h4>
            {details.pricing.additional_fees.length ? <ul>{details.pricing.additional_fees.map((fee) => <li key={fee.fee_id}>{fee.label}: {money(fee.amount, details.pricing.currency)}</li>)}</ul> : <p>No additional fees were supplied. This does not guarantee there are none.</p>}
            <p>Tax: {details.pricing.tax_included === null ? "not specified" : details.pricing.tax_included ? "included in listed prices" : "not included in listed prices"}</p>
            <p className="text-sm">Price updated by source: {timestamp(details.pricing.source_updated_at)}</p>
            <p className="text-sm text-slate-600">Prices received by parking service: {timestamp(details.pricing.service_updated_at)}</p>
          </section>
          <section aria-labelledby="parking-occupancy" className="space-y-3"><h3 id="parking-occupancy" className="text-lg font-semibold">Occupancy estimate</h3><OccupancyInfo value={details.occupancy} /></section>
        </div>
      </section>}

      <footer className="border-t border-slate-300 pt-4 text-xs text-slate-600">
        <p>Location data © <a className="underline" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors (ODbL)</a>; geocoding by <a className="underline" href="https://photon.komoot.io/" target="_blank" rel="noreferrer">Photon/komoot</a>. Address matches may be approximate. Select the matching point and search again if the address is wrong.</p>
      </footer>
    </div>
  );
}
