// Render the service-specific UI selected by logical service identifier.
import ServiceRequestForm from "../../ServiceRequestForm";
import Link from "next/link";
import { Suspense } from "react";
import { connection } from "next/server";
import { notFound, redirect } from "next/navigation";
async function RuntimeForm({serviceId}:{serviceId:string}){await connection();return <ServiceRequestForm serviceId={serviceId} realMode={process.env.CITY_DATA_MODE==="real"}/>;}
const services:Record<string,{title:string;description:string}>={
  "live-traffic":{title:"Live Traffic",description:"Check estimated travel time and congestion for your drive."},
  "construction-incidents":{title:"Construction & Incidents",description:"Find road restrictions or community-reported issues, or share a report."},
  "parking-analytics":{title:"Find Parking",description:"Discover parking facilities near your selected address."},
  "weather-analytics":{title:"Weather",description:"See current weather conditions near your selected address."},
  "transit-analytics":{title:"Public Transit",description:"Find nearby stops and check upcoming scheduled journeys."},
  "gasoline-analytics":{title:"Fuel Stations & Prices",description:"Find nearby stations, compare reported prices and submit a price you have observed."},
};
export default async function ServicePage({params}:{params:Promise<{serviceId:string}>}){
 const {serviceId}=await params;if(serviceId==="traffic-predictor")redirect("/traffic-predictor");if(!Object.hasOwn(services,serviceId))notFound();const service=services[serviceId];
 return <main className="min-h-screen bg-slate-100 p-6 text-slate-900"><section className="mx-auto max-w-xl"><Link href="/" className="font-semibold text-teal-700 underline">← All services</Link><h1 className="mt-5 text-3xl font-bold">{service.title}</h1><p className="mt-2 text-slate-600">{service.description}</p><Suspense fallback={<p>Loading service…</p>}><RuntimeForm serviceId={serviceId}/></Suspense></section></main>;
}
