// Resolve submitted location queries through the server-side geocoder.
import { frontendUrl } from "@/lib/auth";
type Place = {label: string; latitude: number; longitude: number; countryCode?: string};
type Feature = {geometry?: {coordinates?: number[]}; properties?: Record<string, string>};
const cache = new Map<string, { time: number; items: Place[] }>();
let nextRequest = 0;
export async function GET(request: Request) {
  const origin = request.headers.get("origin");
  if (origin && origin !== new URL(frontendUrl).origin) return Response.json({message: "Forbidden"}, {status:403});
  const query = new URL(request.url).searchParams.get("q")?.trim() || "";
  if (query.length < 3 || query.length > 200) return Response.json({message:"Enter an address between 3 and 200 characters."}, {status:400});
  const key = query.toLowerCase(); const saved = cache.get(key);
  if (saved && Date.now() - saved.time < 86400000) return Response.json({items:saved.items});
  if (Date.now() < nextRequest) return Response.json({message:"Please wait a moment before searching again."}, {status:429});
  nextRequest = Date.now() + 1200;
  try {
    const endpoint = new URL(process.env.PHOTON_API_URL || "https://photon.komoot.io/api/");
    endpoint.searchParams.set("q", query); endpoint.searchParams.set("limit", "5");
    // No city bias: search any address supported by Photon.
    const response = await fetch(endpoint, {headers:{"User-Agent":"SmartCityCourseProject/1.0",Accept:"application/json"},cache:"no-store",redirect:"error",signal:AbortSignal.timeout(8000)});
    if (!response.ok) throw new Error();
    const data = await response.json();
    const items: Place[] = (Array.isArray(data.features) ? data.features : []).flatMap((feature: Feature) => {
      const c = feature.geometry?.coordinates, p = feature.properties || {};
      if (!c || !Number.isFinite(c[0]) || !Number.isFinite(c[1]) || Math.abs(c[0]) > 180 || Math.abs(c[1]) > 90) return [];
      const street = [p.housenumber, p.street].filter(Boolean).join(" ");
      const label = [...new Set([p.name, street, p.city || p.town || p.village, p.state, p.country].filter(Boolean))].join(", ");
      return label ? [{label,latitude:c[1],longitude:c[0],countryCode:typeof p.countrycode === "string" && /^[a-z]{2}$/i.test(p.countrycode)?p.countrycode.toUpperCase():undefined}] : [];
    });
    if (cache.size >= 300) cache.delete(cache.keys().next().value!);
    cache.set(key,{time:Date.now(),items}); return Response.json({items});
  } catch { return Response.json({message:"Address search is temporarily unavailable. Please try again later."},{status:502}); }
}
