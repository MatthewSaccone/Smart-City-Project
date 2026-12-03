// Own shared dashboard navigation, location selection and browser session state.
"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";

export type Place = { label: string; latitude: number; longitude: number; countryCode?: string };
const LocationContext = createContext<{ place: Place | null }>({ place: null });
export const useCityLocation = () => useContext(LocationContext);
type Service = {id:string; name:string; description:string; url:string; count:number};
export function AddressSearch({ onSelect, label = "Enter your address", id = "city-address" }: {
  onSelect: (place: Place) => void; label?: string; id?: string;
}) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<Place[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function search(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true); setMessage(""); setItems([]);
    try {
      const response = await fetch(`/api/geocode?q=${encodeURIComponent(query)}`, { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "Address search is unavailable.");
      setItems(data.items);
      if (!data.items.length) setMessage("No matching address. Try adding the city and country.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Address search failed."); }
    finally { setBusy(false); }
  }
  return <div className="city-address-search">
    <form onSubmit={search} className="city-address-form">
      <label htmlFor={id}>{label}</label>
      <div><input id={id} value={query} onChange={e => setQuery(e.target.value)} minLength={3} maxLength={200}
        placeholder="Enter a street, city and country" required autoComplete="street-address" />
        <button disabled={busy} type="submit">{busy ? "Searching…" : "Search"}</button></div>
    </form>
    {message && <p role="alert" className="city-notice">{message}</p>}
    {items.length > 0 && <ul className="city-address-results" aria-label="Choose an address">{items.map((item, index) =>
      <li key={index}><button type="button" onClick={() => { onSelect(item); setQuery(item.label); setItems([]); }}>{item.label}</button></li>
    )}</ul>}
  </div>;
}
function MapView({ place }: { place: Place | null }) {
  const latitude = place?.latitude ?? 42.9849, longitude = place?.longitude ?? -81.2453;
  const bounds = [longitude - .025, latitude - .015, longitude + .025, latitude + .015].join(",");
  const src = `https://www.openstreetmap.org/export/embed.html?bbox=${encodeURIComponent(bounds)}&layer=mapnik${place ? `&marker=${latitude},${longitude}` : ""}`;
  return <div className="city-map"><iframe title="Street map of the selected location" src={src} referrerPolicy="no-referrer" />
    <a className="city-map-link" href={`https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=15/${latitude}/${longitude}`} target="_blank" rel="noreferrer">Open larger map ↗</a>
  </div>;
}
export default function CityShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/sign-in" || pathname === "/sign-up") return <>{children}</>;
  return <DashboardShell>{children}</DashboardShell>;
}
function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const selected = pathname === "/traffic-predictor" ? "traffic-predictor" : pathname.split("/services/")[1];
  const [place, setPlace] = useState<Place | null>(null);
  const [hidden, setHidden] = useState(false);
  const [notice, setNotice] = useState("");
  const [catalogue, setCatalogue] = useState<Service[] | null>(null);
  const [search, setSearch] = useState("");
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  useEffect(() => {
    let active = true;
    fetch("/api/auth/session", {cache:"no-store"}).then(r => r.ok ? r.json() : {signedIn:false}).then(d => { if(active) setSignedIn(d.signedIn === true); }).catch(() => { if(active) setSignedIn(false); });
    return () => {active = false;};
  }, [pathname]);
  useEffect(() => {
    try { const saved = JSON.parse(sessionStorage.getItem("city-place") || "null");
      if (saved && typeof saved.label === "string" && Number.isFinite(saved.latitude) && Number.isFinite(saved.longitude)) setPlace(saved);
    } catch { /* No saved location. */ }
  }, []);
  useEffect(() => {
    let active = true;
    let revision = 0;
    async function refresh() {
      const current = ++revision;
      try { const response = await fetch(`/api/service-status?q=${encodeURIComponent(search)}`, { cache: "no-store" });
        if (!response.ok) throw new Error();
        const data = await response.json(); if (active && current === revision) setCatalogue(data.catalogue);
      } catch { if (active && current === revision) setCatalogue(null); }
    }
    void refresh(); const interval = setInterval(refresh, 15000);
    const events = new EventSource("/api/service-events");
    events.onopen = () => { void refresh(); };
    for (const event of ["service.registered","service.deregistered","service.expired","service.updated"]) {
      events.addEventListener(event, () => { void refresh(); });
    }
    return () => { active = false; clearInterval(interval); events.close(); };
  }, [search]);
  function choose(item: Place) {
    setPlace(item); setNotice("");
    try { sessionStorage.setItem("city-place", JSON.stringify(item)); } catch { /* Storage can be disabled. */ }
  }
  return <LocationContext.Provider value={{ place }}><div className="city-app">
    <header className="city-header"><Link href="/" className="city-brand">Smart City<span>Worldwide location search</span></Link>
      <nav aria-label="Authentication">{signedIn === true ? <form method="post" action="/api/auth/logout"><button type="submit">Sign out of dashboard</button></form> : signedIn === false ? <><Link href="/sign-in">Sign in</Link><Link className="sc-nav-register" href="/sign-up">Create account</Link></> : <span>Checking session…</span>}</nav>
    </header>
    <div className="city-workspace"><MapView place={place} />
      <button className="city-toggle" type="button" aria-expanded={!hidden} aria-controls="city-panel" onClick={() => setHidden(!hidden)}>{hidden ? "☰ Show services" : "‹ Hide panel"}</button>
      {!hidden && <aside id="city-panel" className="city-panel" aria-label={selected ? "Service form" : "Available services"}>
        {selected ? <>{place && <div className="city-current">Selected location<strong>{place.label}</strong></div>}{children}</> : <>
          <h1>List of Available Services</h1><p className="city-muted">Choose a location, then open a service.</p>
          <label>Search services <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by service name" /></label>
          {catalogue === null && <p role="status">Service availability is temporarily unknown.</p>}
          {catalogue?.length === 0 && <p role="status">No matching available services.</p>}
          <ul className="city-services">{catalogue?.map(service => <li key={service.id}>
            <Link href={service.url} onClick={event => {
              if (!place) { event.preventDefault(); setNotice("Please search for and select a valid address first."); }
            }}><span>{service.name}</span><span className="city-badge is-available">{service.count > 0 ? "Available" : "Unavailable"}</span></Link>
          </li>)}</ul><p className="city-muted">Service availability updates automatically.</p></>}
        {notice && <p role="alert" className="city-notice">{notice}</p>}
      </aside>}
      <div className="city-location"><AddressSearch onSelect={choose} />
        {place && <p className="city-location-label">Using: {place.label}</p>}
        <p className="city-attribution">Map © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a> · Address search by Photon</p>
      </div>
    </div>
  </div></LocationContext.Provider>;
}
