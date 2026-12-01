"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { AddressSearch, useCityLocation, type Place } from "./CityShell";

type Props = {
  serviceId: string;
  action: string;
  children: ReactNode;
};

export default function ServiceRequestForm({
  serviceId,
  action,
  children,
}: Props) {
  const formRef = useRef<HTMLFormElement>(null);
  const { place } = useCityLocation();
  const [radius, setRadius] = useState(1000);
  function fill(name: string, value: number) {
    const field = formRef.current?.elements.namedItem(name);
    if (field instanceof HTMLInputElement) field.value = String(value);
  }
  function destination(item: Place) {
    fill("destination_latitude", item.latitude);
    fill("destination_longitude", item.longitude);
  }
  useEffect(() => {
    if (!place) return;
    fill("latitude", place.latitude); fill("longitude", place.longitude);
    fill("start_latitude", place.latitude); fill("start_longitude", place.longitude);
    if (serviceId === "parking-analytics") {
      const dy = radius / 111320;
      const dx = radius / (111320 * Math.max(.01, Math.cos(place.latitude * Math.PI / 180)));
      fill("south", Math.max(-90, place.latitude - dy)); fill("north", Math.min(90, place.latitude + dy));
      fill("west", Math.max(-180, place.longitude - dx)); fill("east", Math.min(180, place.longitude + dx));
    }
  }, [place, radius, serviceId]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [result, setResult] = useState("");
  const [instance, setInstance] = useState("");
  const [dataMode, setDataMode] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;

    setMessage("");
    setResult("");
    setInstance("");
    setDataMode("");

    const form = new FormData(event.currentTarget);
    form.set("serviceId", serviceId);

    if (serviceId === "gasoline-analytics" && form.get("operation") === "report") {
      // Keep the same key on retries. Rotate only after successful acceptance.
      const keyField = event.currentTarget.elements.namedItem("idempotency_key");
      if (keyField instanceof HTMLInputElement) {
        if (!keyField.value) keyField.value = crypto.randomUUID();
        form.set("idempotency_key", keyField.value);
      }
    }
    if (serviceId === "traffic-predictor" && form.get("operation") !== "history") {
      const value = form.get("forecastTime");
      const date = new Date(typeof value === "string" ? value : "");

      if (!Number.isFinite(date.getTime())) {
        setMessage("Choose a valid forecast date and time.");
        return;
      }

      form.set("forecast_time_utc", date.toISOString());
    }

    setBusy(true);

    try {
      const response = await fetch("/api/service-request", {
        method: "POST",
        body: form,
      });

      const data = await response.json().catch(() => null);

      if (!response.ok) {
        setMessage(
          typeof data?.message === "string"
            ? data.message
            : `The request failed (HTTP ${response.status}). Please try again.`,
        );
        return;
      }

      if (data === null) {
        setMessage("The server did not return a JSON result.");
        return;
      }

      setResult(JSON.stringify(data, null, 2));
      setInstance(response.headers.get("X-Service-Instance") || "");
      setDataMode(response.headers.get("X-Data-Mode") || "");
      if (form.get("operation") === "report") {
        const keyField = formRef.current?.elements.namedItem("idempotency_key");
        if (keyField instanceof HTMLInputElement) keyField.value = "";
      }
    } catch {
      setMessage("Could not reach the dashboard server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    {serviceId === "live-traffic" && <div className="city-destination"><AddressSearch id="destination-address" label="Destination address" onSelect={destination} /><p>Choose a destination to fill the fields below.</p></div>}
    <form ref={formRef} onSubmit={submit} className="mt-6 grid gap-4 rounded-xl bg-white p-6">
      {serviceId === "parking-analytics" && <label className="grid gap-1">Search radius (metres)
        <input type="number" min="50" max="50000" step="50" value={radius}
          onChange={e => setRadius(Math.min(50000, Math.max(50, Number(e.target.value) || 50)))} className="rounded-md border border-slate-300 p-2" />
        <span className="city-muted">The selected address and radius set the search bounds below.</span>
      </label>}
      {children}

      <button
        type="submit"
        disabled={busy}
        className="rounded-md bg-teal-700 px-4 py-2 font-semibold text-white disabled:opacity-50"
      >
        {busy ? "Loading…" : action}
      </button>

      {message && (
        <p role="alert" className="text-sm text-red-700">
          {message}
          {message.includes("Sign in") && <> <a href="/api/auth/login" className="underline">Sign in with Authentik</a></>}
        </p>
      )}

      {instance && <p className="city-muted">Served by instance: {instance}</p>}
    {dataMode === "synthetic-demo" && <p role="status" className="city-muted">Synthetic historical demonstration data — not real traffic measurements.</p>}
    {result && (
        <section aria-label="Service result" aria-live="polite" className="min-w-0">
          <h2 className="mb-2 font-semibold">Service result</h2>
          <pre className="overflow-auto rounded-md bg-slate-100 p-3 text-sm">
            {result}
          </pre>
        </section>
      )}
    </form>
    </>
  );
}