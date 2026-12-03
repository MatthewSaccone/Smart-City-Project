// Expose the dedicated parking search page.
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { connection } from "next/server";
import ServiceRequestForm from "../../ServiceRequestForm";
import ParkingSearch from "./ParkingSearch";

export const metadata: Metadata = {
  title: "Parking near a place | Smart City",
  description: "Find nearby parking, compare listed rates and check the age of occupancy estimates.",
};

function LegacyPage() {
  return (
    <main className="min-h-screen bg-slate-50 px-4 py-8 text-slate-950 sm:px-8">
      <div className="mx-auto max-w-5xl space-y-6">
        <Link href="/" className="inline-block rounded text-sm font-medium text-blue-800 underline focus-visible:outline-2 focus-visible:outline-offset-4">Back to services</Link>
        <header className="space-y-2">
          <p className="text-sm font-semibold uppercase tracking-wider text-slate-600">Smart City · S4</p>
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Parking near a place</h1>
          <p className="max-w-2xl text-slate-700">Search for a destination, choose the matching location, then view nearby facilities, listed prices and occupancy estimates.</p>
        </header>
        <ParkingSearch />
      </div>
    </main>
  );
}

// Select the interface at request time, after Docker supplies runtime variables.
async function RuntimePage() {
  await connection();
  if (process.env.CITY_DATA_MODE !== "real") return <LegacyPage />;
  return (
    <main className="min-h-screen bg-slate-100 p-6 text-slate-900">
      <section className="mx-auto max-w-xl">
        <Link href="/" className="font-semibold text-teal-700 underline">← All services</Link>
        <h1 className="mt-5 text-3xl font-bold">Find Parking</h1>
        <p className="mt-2 text-slate-600">Discover parking facilities near your selected address.</p>
        <ServiceRequestForm serviceId="parking-analytics" realMode={true} />
      </section>
    </main>
  );
}

export default function ParkingPage() {
  return <Suspense fallback={<p>Loading service…</p>}><RuntimePage /></Suspense>;
}
