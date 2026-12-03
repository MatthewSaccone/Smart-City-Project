// Forward transit requests through the server-side service consumer.
import { accessToken, frontendUrl } from "@/lib/auth";
import { DiscoveryError, invokeDiscovered } from "@/lib/discovery.mjs";

const headers = { "Cache-Control": "no-store" };
const failure = (message: string, status: number) => Response.json({ message }, { status, headers });
const identifier = (value: unknown): value is string => typeof value === "string" &&
  value.length <= 128 && Boolean(value.trim()) && !/[\u0000-\u001f\u007f]/.test(value) && ![".", ".."].includes(value);

// Only S6 reads, using the existing HTTP-only Authentik session.
export async function POST(request: Request) {
  if (request.headers.get("origin") !== new URL(frontendUrl).origin) return failure("This request must come from the Smart City dashboard.", 403);
  const token = await accessToken();
  if (!token) return failure("Sign in with Authentik using the link above, then try your transit search again.", 401);
  let body: Record<string, unknown>;
  try {
    const reader = request.body?.getReader();
    if (!reader) return failure("The transit request is empty.", 400);
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > 4096) { await reader.cancel(); return failure("The transit request is too large.", 413); }
        chunks.push(value);
      }
    } finally { reader.releaseLock(); }
    const bytes = new Uint8Array(size);
    let index = 0;
    for (const chunk of chunks) { bytes.set(chunk, index); index += chunk.byteLength; }
    const parsed: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error();
    body = parsed as Record<string, unknown>;
  } catch { return failure("Could not read the transit request. Please check your inputs and retry.", 400); }

  // Build only a relative service path; discovery supplies the actual upstream.
  const url = new URL("/v1/transit/", "http://request-path.invalid");
  const allowed = new Set(["action"]);
  if (body.action !== "locations") allowed.add("offset");
  const offset = body.offset ?? 0;
  if (typeof offset !== "number" || !Number.isSafeInteger(offset) || offset < 0) return failure("Choose a valid results page.", 422);
  url.searchParams.set("limit", "10");
  url.searchParams.set("offset", String(offset));
  const query = () => typeof body.query === "string" && body.query.trim().length >= 1 && body.query.length <= 200 &&
    /[\p{L}\p{N}]/u.test(body.query) && !/[\u0000-\u001f\u007f]/.test(body.query);
  function addScope(key: "stop_id" | "route_id") {
    allowed.add(key);
    if (body[key] === undefined || body[key] === "") return true;
    if (!identifier(body[key])) return false;
    url.searchParams.set(key, body[key]);
    return true;
  }

  switch (body.action) {
    case "stopNames":
    case "routeNames":
      allowed.add("query"); allowed.add("mode");
      if (!query()) return failure("Enter a stop name, route name or route number (1–200 characters).", 422);
      url.pathname += body.action === "stopNames" ? "stops/search" : "routes/search";
      url.searchParams.set("query", (body.query as string).trim());
      break;
    case "routeStops":
      allowed.add("route_id");
      if (!identifier(body.route_id)) return failure("Choose a route from the results.", 422);
      url.pathname += `routes/${encodeURIComponent(body.route_id)}/stops`;
      break;
    case "locations":
      allowed.add("query");
      if (!query() || (body.query as string).trim().length < 3) return failure("Enter a street and city, address, landmark or postal code (3–200 characters).", 422);
      url.pathname += "locations";
      url.search = "";
      url.searchParams.set("query", (body.query as string).trim());
      break;
    case "nearby": {
      for (const key of ["location_id", "latitude", "longitude", "radius_m", "mode"]) allowed.add(key);
      const radius = body.radius_m ?? 1000;
      if (body.location_id !== undefined) {
        if (typeof body.location_id !== "string" || !/^loc_[a-f0-9]{24}$/.test(body.location_id) || body.latitude !== undefined || body.longitude !== undefined) return failure("Choose a matching destination ID or a selected map point.", 422);
        url.searchParams.set("location_id", body.location_id);
      } else {
        if (typeof body.latitude !== "number" || !Number.isFinite(body.latitude) || Math.abs(body.latitude) > 90 ||
            typeof body.longitude !== "number" || !Number.isFinite(body.longitude) || Math.abs(body.longitude) > 180) return failure("Choose a matching destination first.", 422);
        url.searchParams.set("latitude", String(body.latitude));
        url.searchParams.set("longitude", String(body.longitude));
      }
      if (typeof radius !== "number" || !Number.isFinite(radius) || radius <= 0 || radius > 20000) return failure("Choose a radius above zero and no more than 20 km.", 422);
      url.pathname += "nearby";
      url.searchParams.set("radius_m", String(radius));
      break;
    }
    case "arrivals": {
      for (const key of ["stop_id", "route_id", "window_minutes", "start_at"]) allowed.add(key);
      const window = body.window_minutes ?? 60;
      if (!identifier(body.stop_id) || !addScope("route_id")) return failure("Choose a stop and a valid route filter.", 422);
      if (typeof window !== "number" || !Number.isInteger(window) || window < 1 || window > 180) return failure("Choose an arrival window between 1 and 180 minutes.", 422);
      url.pathname += `stops/${encodeURIComponent(body.stop_id)}/arrivals`;
      url.searchParams.set("window_minutes", String(window));
      if (body.start_at !== undefined && body.start_at !== "") {
        if (typeof body.start_at !== "string" || !/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(body.start_at) || !Number.isFinite(Date.parse(body.start_at))) return failure("Choose a valid start time with a timezone.", 422);
        url.searchParams.set("start_at", body.start_at);
      }
      break;
    }
    case "delays":
    case "disruptions":
      if (!addScope("stop_id") || !addScope("route_id") || !(url.searchParams.has("stop_id") || url.searchParams.has("route_id"))) return failure("Choose a stop or route for reported updates.", 422);
      url.pathname += body.action;
      break;
    case "occupancy":
      if (!addScope("route_id") || !url.searchParams.has("route_id")) return failure("Choose a route to view reported occupancy.", 422);
      url.pathname += "occupancy";
      break;
    default:
      return failure("Choose one of the available transit operations.", 400);
  }
  if (allowed.has("mode") && body.mode !== undefined && body.mode !== "") {
    if (typeof body.mode !== "string" || !["bus", "tram", "train"].includes(body.mode)) return failure("Choose bus, tram, train or all modes.", 422);
    url.searchParams.set("mode", body.mode);
  }
  if (Object.keys(body).some((key) => !allowed.has(key))) return failure("The transit request contains an unsupported field.", 422);

  try {
    const { response, instanceId } = await invokeDiscovered("transit-analytics", url.pathname + url.search, { method: "GET", headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000) });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const message = response.status === 401 ? "Your session expired. Sign in with Authentik again using the link above." :
        response.status === 403 ? "Your account cannot read transit information. Contact the project team." :
        typeof data?.error?.message === "string" ? data.error.message : "Transit information is temporarily unavailable. Please retry.";
      const retry = response.headers.get("Retry-After");
      return Response.json({ message }, { status: response.status, headers: {
        ...headers, ...(retry && /^\d{1,5}$/.test(retry) ? { "Retry-After": retry } : {}),
      } });
    }
    if (!data || typeof data !== "object") return failure("Transit returned an unreadable response. Please retry.", 502);
    return Response.json(data, { headers: { ...headers, "X-Service-Instance": instanceId } });
  } catch (error) {
    if (error instanceof DiscoveryError) return failure("No healthy transit service instance is currently available. Please retry.", 503);
    const timeout = error instanceof Error && ["TimeoutError", "AbortError"].includes(error.name);
    return failure(timeout ? "Transit took too long to respond. Please retry." : "Could not connect to transit. Check that the service is running, then retry.", timeout ? 504 : 502);
  }
}
