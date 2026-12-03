// Provide the traffic predictor entry page.
import Link from "next/link";
import { Suspense } from "react";
import { connection } from "next/server";
async function RuntimeForm({serviceId}:{serviceId:string}){await connection();return <ServiceRequestForm serviceId={serviceId} realMode={process.env.CITY_DATA_MODE==="real"}/>;}
import ServiceRequestForm from "../ServiceRequestForm";
export default function TrafficPredictorPage(){return <main className="min-h-screen bg-slate-100 p-6 text-slate-900"><section className="mx-auto max-w-xl"><Link href="/" className="font-semibold text-teal-700 underline">← All services</Link><h1 className="mt-5 text-3xl font-bold">Plan Your Drive</h1><p className="mt-2 text-slate-600">Explore historical traffic patterns or estimate conditions for a future journey.</p><Suspense fallback={<p>Loading service…</p>}><RuntimeForm serviceId="traffic-predictor"/></Suspense></section></main>}
