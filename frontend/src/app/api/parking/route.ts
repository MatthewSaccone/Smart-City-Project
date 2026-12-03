// Forward parking operations through the server-side service consumer.
import { accessToken, frontendUrl } from "@/lib/auth";
import { DiscoveryError, invokeDiscovered } from "@/lib/discovery.mjs";

const headers = { "Cache-Control": "no-store" };
const failure = (message: string, status: number) => Response.json({ message }, { status, headers });

// This S4-only handler never accepts an upstream URL or exposes session tokens.
export async function POST(request: Request) {
  if (request.headers.get("origin") !== new URL(frontendUrl).origin) {
    return failure("This request must come from the Smart City dashboard.", 403);
  }
  const token = await accessToken();
  if (!token) return failure("Sign in with Authentik using the link above, then try your search again.", 401);

  let body: Record<string, unknown>;
  try {
    // The form sends tiny JSON messages. Bound input before parsing or forwarding.
    const reader = request.body?.getReader();
    if (!reader) return failure("The parking request is empty.", 400);
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > 4096) {
          await reader.cancel();
          return failure("The parking request is too large.", 413);
        }
        chunks.push(value);
      }
    } finally {
      reader.releaseLock();
    }
    const bytes = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    const raw = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error();
    body = parsed as Record<string, unknown>;
  } catch {
    return failure("Could not read the parking request. Check your inputs and retry.", 400);
  }

  // Build only a relative service path; discovery supplies the actual upstream.
  const url = new URL("/v1/parking/", "http://request-path.invalid");

  const allowed = new Set(["action"]);
  switch (body.action) {
    case "locations":
      allowed.add("query");
      if (typeof body.query !== "string" || body.query.trim().length < 3 || body.query.length > 200) {
        return failure("Enter an address, street and city, landmark or postal code (3–200 characters).", 422);
      }
      url.pathname += "locations";
      url.searchParams.set("query", body.query.trim());
      break;
    case "nearby": {
      for (const key of ["location_id", "latitude", "longitude", "radius_m", "facility_status", "availability_status", "sort_by", "offset"]) allowed.add(key);
      if (body.location_id !== undefined) {
        if (typeof body.location_id !== "string" || !/^loc_[a-f0-9]{24}$/.test(body.location_id) || body.latitude !== undefined || body.longitude !== undefined) {
          return failure("Choose a matching location ID or a selected map point.", 422);
        }
        url.searchParams.set("location_id", body.location_id);
      } else {
        if (typeof body.latitude !== "number" || !Number.isFinite(body.latitude) || Math.abs(body.latitude) > 90 ||
            typeof body.longitude !== "number" || !Number.isFinite(body.longitude) || Math.abs(body.longitude) > 180) {
          return failure("Choose a matching location before searching for parking.", 422);
        }
        url.searchParams.set("latitude", String(body.latitude));
        url.searchParams.set("longitude", String(body.longitude));
      }
      const radius = body.radius_m ?? 1000;
      const offset = body.offset ?? 0;
      if (typeof radius !== "number" || !Number.isFinite(radius) || radius < 50 || radius > 5000 ||
          typeof offset !== "number" || !Number.isSafeInteger(offset) || offset < 0) {
        return failure("Choose a radius between 50 and 5,000 metres and a valid results page.", 422);
      }
      url.pathname += "nearby";
      url.searchParams.set("radius_m", String(radius));
      url.searchParams.set("offset", String(offset));
      url.searchParams.set("limit", "10");
      for (const [key, choices] of Object.entries({
        facility_status: ["open", "closed", "unknown"],
        availability_status: ["available", "full", "closed", "unknown"],
        sort_by: ["distance_m", "name", "facility_id"],
      })) {
        const value = body[key];
        if (value === undefined || value === "") continue;
        if (typeof value !== "string" || !choices.includes(value)) return failure("Choose one of the listed parking filters.", 422);
        url.searchParams.set(key, value);
      }
      break;
    }
    case "details":
      allowed.add("facility_id");
      if (typeof body.facility_id !== "string" || !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(body.facility_id)) {
        return failure("Choose a valid parking facility.", 422);
      }
      url.pathname += `facilities/${body.facility_id}`;
      break;
    default:
      return failure("Choose location search, nearby parking or facility details.", 400);
  }
  if (Object.keys(body).some((key) => !allowed.has(key))) return failure("The parking request contains an unsupported field.", 422);

  try {
    const { response, instanceId } = await invokeDiscovered("parking-analytics", url.pathname + url.search, { method: "GET",
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data?.error?.message;
      const message = response.status === 401 ? "Your session expired. Sign in with Authentik again using the link above." :
        response.status === 403 ? "Your account is not allowed to read parking information. Contact the project team." :
        typeof detail === "string" ? detail : "Parking information is temporarily unavailable. Please try again.";
      const retryAfter = response.headers.get("Retry-After");
      return Response.json({ message }, { status: response.status, headers: {
        ...headers, ...(retryAfter && /^\d{1,5}$/.test(retryAfter) ? { "Retry-After": retryAfter } : {}),
      } });
    }
    if (!data || typeof data !== "object") return failure("Parking returned an unreadable response. Please try again.", 502);
    return Response.json(data, { headers: { ...headers, "X-Service-Instance": instanceId } });
  } catch (error) {
    if (error instanceof DiscoveryError) return failure("No healthy parking service instance is currently available. Please retry.", 503);
    const timedOut = error instanceof Error && ["TimeoutError", "AbortError"].includes(error.name);
    return failure(timedOut ? "Parking took too long to respond. Please try again." : "Could not connect to parking. Check that the service is running, then retry.", timedOut ? 504 : 502);
  }
}
