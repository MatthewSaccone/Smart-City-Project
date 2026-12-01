// Server-side consumer. The registry is a trusted internal control plane.
const counters = new Map();
export class DiscoveryError extends Error {}
export async function discover(serviceId, fetcher = fetch) {
  const registry = (process.env.REGISTRY_API_URL || "http://localhost:8090").replace(/\/$/, "");
  const response = await fetcher(`${registry}/v1/services/${encodeURIComponent(serviceId)}`, {
    cache: "no-store", redirect: "error", signal: AbortSignal.timeout(3000),
  });
  if (!response.ok) throw new DiscoveryError("No available instances or registry unavailable.");
  const data = await response.json();
  if (data.service_id !== serviceId || !Array.isArray(data.instances)) throw new DiscoveryError("Invalid discovery response.");
  const now = Date.now();
  const instances = data.instances.filter(item => {
    try {
      const url = new URL(item.endpoint);
      return item.service_id === serviceId && typeof item.instance_id === "string" &&
        item.status === "healthy" && Date.parse(item.lease_expires_at) > now &&
        ["http:", "https:"].includes(url.protocol) && !url.username && !url.password &&
        url.pathname === "/" && !url.search && !url.hash;
    } catch { return false; }
  }).sort((a,b) => a.instance_id.localeCompare(b.instance_id));
  if (!instances.length) throw new DiscoveryError("No available instances.");
  const index = (counters.get(serviceId) || 0) % instances.length;
  counters.set(serviceId, index + 1);
  return [...instances.slice(index), ...instances.slice(0,index)];
}
export async function invokeDiscovered(serviceId, path, options, fetcher = fetch) {
  if (!path.startsWith("/") || path.startsWith("//")) throw new Error("Invalid relative service path");
  let instances;
  try { instances = await discover(serviceId, fetcher); }
  catch { throw new DiscoveryError("The service registry could not find an available instance."); }
  const safe = ["GET", "HEAD"].includes((options.method || "GET").toUpperCase());
  const candidates = instances.slice(0, safe ? 2 : 1);
  for (let i = 0; i < candidates.length; i++) {
    const instance = candidates[i];
    const url = new URL(path, instance.endpoint);
    try {
      const response = await fetcher(url, {...options, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000)});
      if (safe && [502,503,504].includes(response.status) && i + 1 < candidates.length) {
        await response.body?.cancel();
        continue;
      }
      return {response, instanceId: instance.instance_id};
    } catch (error) { if (i + 1 === candidates.length) throw error; }
  }
  throw new DiscoveryError("No available instances.");
}
