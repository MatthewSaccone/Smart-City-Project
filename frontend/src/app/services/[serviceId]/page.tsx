import ServiceRequestForm from "../../ServiceRequestForm";
import { redirect } from "next/navigation";
import Link from "next/link";
import { notFound } from "next/navigation";

type Field = {
  label: string;
  name: string;
  type?: "text" | "number";
  value?: string;
  min?: number;
  max?: number;
};

type Service = {
  title: string;
  description: string;
  action: string;
  fields: Field[];
};

function coordinates(
  prefix = "",
  latitude = "43.0096",
  longitude = "-81.2737",
): Field[] {
  const label = prefix ? `${prefix} ` : "";
  const name = prefix ? `${prefix.toLowerCase()}_` : "";

  return [
    { label: `${label}Latitude`, name: `${name}latitude`, type: "number",
      value: latitude, min: -90, max: 90 },
    { label: `${label}Longitude`, name: `${name}longitude`, type: "number",
      value: longitude, min: -180, max: 180 },
  ];
}

const radius: Field = {
  label: "Search radius (metres)",
  name: "radius_m",
  type: "number",
  value: "1000",
  min: 1,
};

const services = new Map<string, Service>([
  ["live-traffic", {
    title: "Live Traffic Analytics",
    description: "Check current congestion and estimated delay between two points.",
    action: "Check traffic",
    fields: [
      ...coordinates("Start"),
      ...coordinates("Destination", "42.9915", "-81.2495"),
    ],
  }],
  ["construction-incidents", {
    title: "Construction & Incidents",
    description: "Find roadwork and reported incidents near a location.",
    action: "Find incidents",
    fields: [...coordinates(), radius],
  }],
  ["parking-analytics", {
    title: "Parking Analytics",
    description: "Search for parking facilities within a sample area in London, Ontario.",
    action: "Find parking",
    fields: [
      { label: "South latitude", name: "south", type: "number",
        value: "42.9800", min: -90, max: 90 },
      { label: "North latitude", name: "north", type: "number",
        value: "43.0100", min: -90, max: 90 },
      { label: "West longitude", name: "west", type: "number",
        value: "-81.2700", min: -180, max: 180 },
      { label: "East longitude", name: "east", type: "number",
        value: "-81.2300", min: -180, max: 180 },
    ],
  }],
  ["weather-analytics", {
    title: "Weather Analytics",
    description: "Look up current weather conditions for a location.",
    action: "View weather",
    fields: coordinates(),
  }],
  ["transit-analytics", {
    title: "Public Transit Analytics",
    description: "Check upcoming arrivals at a stop. Use a valid stop ID once the API is connected.",
    action: "Check arrivals",
    fields: [{ label: "Stop ID", name: "stop_id" }],
  }],
  ["gasoline-analytics", {
    title: "Gasoline Price Analytics",
    description: "Find nearby catalogued stations and the latest user-reported prices. Demo stations are explicitly labelled; reports are not verified live prices.",
    action: "Find gasoline prices",
    fields: [...coordinates(), radius, {label: "Fuel type (e.g. regular_87 or diesel)", name: "fuel_type", value: "regular_87"}],
  }],
]);

export default async function ServicePage({
  params,
}: {
  params: Promise<{ serviceId: string }>;
}) {
  const { serviceId } = await params;
  if (serviceId === "traffic-predictor") redirect("/traffic-predictor");
  const service = services.get(serviceId);

  if (!service) notFound();

  const fields = service.fields.map((field) => (
    <label key={field.name} className="grid gap-1">
      {field.label}
      <input
        name={field.name}
        type={field.type ?? "text"}
        defaultValue={field.value}
        min={field.min}
        max={field.max}
        step={field.type === "number" ? "any" : undefined}
        required
        className="rounded-md border border-slate-300 p-2"
      />
    </label>
  ));

  return (
    <main className="min-h-screen bg-slate-100 p-6 text-slate-900">
      <section className="mx-auto max-w-xl">
        <Link href="/" className="font-semibold text-teal-700 underline">
          ← All services
        </Link>

        <h1 className="mt-5 text-3xl font-bold">{service.title}</h1>
        <p className="mt-2 text-slate-600">{service.description}</p>

      {["parking-analytics", "live-traffic", "construction-incidents", "weather-analytics", "transit-analytics", "gasoline-analytics"].includes(serviceId) ? (
          <ServiceRequestForm serviceId={serviceId} action={service.action}>
            {fields}
            {serviceId === "gasoline-analytics" && <label className="grid gap-1">Operation
              <select name="operation" className="rounded-md border border-slate-300 p-2">
                <option value="search">Search stations</option>
                <option value="compare">Compare reported prices</option>
              </select>
            </label>}
          </ServiceRequestForm>
        ) : (
          <div className="mt-6 grid gap-4 rounded-xl bg-white p-6">
            {fields}
            <button
              type="button"
              disabled
              className="rounded-md bg-slate-200 px-4 py-2 text-slate-600"
            >
              {service.action}
            </button>
            <p className="text-sm text-slate-600">
              This service is not connected yet.
            </p>
          </div>
        )}
        {serviceId === "gasoline-analytics" && <>
          <h2 className="mt-8 text-xl font-semibold">Submit a price report</h2>
          <p className="city-muted">Use a station ID from search results. All submissions are unverified user reports.</p>
          <ServiceRequestForm serviceId={serviceId} action="Submit price report">
            <input type="hidden" name="operation" value="report" />
            <input type="hidden" name="idempotency_key" defaultValue="" />
            <label className="grid gap-1">Station ID<input name="station_id" required className="rounded-md border border-slate-300 p-2" /></label>
            <label className="grid gap-1">Fuel grade<select name="fuel_type" className="rounded-md border border-slate-300 p-2">
              {["regular_87","midgrade_89","premium_91","premium_93","diesel"].map(f => <option key={f}>{f}</option>)}
            </select></label>
            <label className="grid gap-1">Price (CAD/L)<input name="price_per_litre" type="number" min="0.001" max="20" step="0.001" required className="rounded-md border border-slate-300 p-2" /></label>
          </ServiceRequestForm>
        </>}
      </section>
    </main>
  );
}