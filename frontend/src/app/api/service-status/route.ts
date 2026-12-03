// Provide the dashboard with service availability from the registry.
export async function GET(request: Request) {
  try {
    const q = new URL(request.url).searchParams.get("q") || "";
    const registry = process.env.REGISTRY_API_URL || "http://localhost:8090";
    const response = await fetch(`${registry}/v1/services?q=${encodeURIComponent(q)}`, {cache:"no-store",redirect:"error",signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!Array.isArray(data.services)) throw new Error();
    const services: Record<string, number> = {};
    const catalogue = [];
    for (const item of data.services) {
      if (typeof item.service_id !== "string" || !/^[a-z][a-z0-9-]{1,62}$/.test(item.service_id) || !Number.isFinite(item.healthy_instance_count)) continue;
      if (item.url !== `/services/${item.service_id}`) continue;
      services[item.service_id] = Math.max(0,item.healthy_instance_count);
      catalogue.push({id:item.service_id, name:String(item.name), description:String(item.description), url:item.url, count:services[item.service_id]});
    }
    return Response.json({services,catalogue}, {headers:{"Cache-Control":"no-store"}});
  } catch { return Response.json({message:"Service availability is temporarily unknown."}, {status:503}); }
}
