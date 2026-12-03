// Relay registry lifecycle events so the dashboard can update service availability.
// Registry events carry only IDs and lifecycle metadata, never private endpoints.
export async function GET(request: Request) {
  const registry = process.env.REGISTRY_API_URL || "http://localhost:8090";
  const cursor = request.headers.get("last-event-id");
  if (cursor && !/^\d{1,18}$/.test(cursor)) return new Response("Invalid event cursor", {status:400});
  try {
    const upstream = await fetch(`${registry}/v1/events`, {
      cache:"no-store", redirect:"error", signal:request.signal,
      headers:cursor ? {"Last-Event-ID":cursor} : {},
    });
    if (!upstream.ok || !upstream.body) return new Response("Registry unavailable", {status:503});
    return new Response(upstream.body,{headers:{"Content-Type":"text/event-stream","Cache-Control":"no-cache","X-Accel-Buffering":"no"}});
  } catch { return new Response("Registry unavailable", {status:503}); }
}
